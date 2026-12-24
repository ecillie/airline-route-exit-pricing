"""Run every ingestion source in order, or one named source."""

import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import requests

from ..util.paths import raw_dir
from . import airports, b43, custom, db1b, on_time, p6, p10, p12, t100
from .b43.download import DEFAULT_RANGE as B43_RANGE
from .common.manifest import read_manifest
from .common.periods import Kind, resolve
from .db1b.download import DEFAULT_RANGE as DB1B_RANGE
from .on_time.download import DEFAULT_RANGE as ON_TIME_RANGE
from .p6.download import DEFAULT_RANGE as P6_RANGE
from .p10.download import DEFAULT_RANGE as P10_RANGE
from .p12.download import DEFAULT_RANGE as P12_RANGE
from .t100.download import DEFAULT_RANGE as T100_RANGE

CBD_CSV_NAME = "airport_cbd_distances.csv"
ATTEMPTS = 3


class IngestError(RuntimeError):
    """One or more sources failed.

    ``failures`` holds each failed source's exception; ``fetched`` holds the periods fetched by
    the sources that succeeded.
    """

    def __init__(self, failures: dict[str, Exception], fetched: dict[str, list[str]]) -> None:
        self.failures = failures
        self.fetched = fetched
        causes = "; ".join(f"{name} ({_describe(exc)})" for name, exc in failures.items())
        super().__init__(f"Ingestion failed for {causes}")


def _describe(error: Exception) -> str:
    """The error's type and message on one line."""
    return f"{type(error).__name__}: {' '.join(str(error).split())}"


def _ingest_custom(folder: Path, *, session: requests.Session | None) -> list[str]:
    csv_path = folder / CBD_CSV_NAME
    if not csv_path.is_file():
        raise FileNotFoundError(f"No CBD distances CSV; expected it at {csv_path}")
    return [custom.ingest_custom(csv_path, folder)]


_SOURCES: dict[str, Callable[..., list[str]]] = {
    "on_time": on_time.download_on_time,
    "t100": t100.download_t100,
    "db1b": db1b.download_db1b,
    "p12": p12.download_p12,
    "p6": p6.download_p6,
    "p10": p10.download_p10,
    "b43": b43.download_b43,
    "airports": airports.download_master,
    "custom": _ingest_custom,
}


@dataclass(frozen=True, slots=True)
class _Periods:
    """How a source that downloads by period names the first and last period of a year."""

    kind: Kind
    default: tuple[str, str]
    first: str = "{}"
    last: str = "{}"


_PERIODS = {
    "on_time": _Periods("month", ON_TIME_RANGE, "{}-01", "{}-12"),
    "t100": _Periods("year", T100_RANGE),
    "db1b": _Periods("quarter", DB1B_RANGE, "{}Q1", "{}Q4"),
    "p12": _Periods("year", P12_RANGE),
    "p6": _Periods("year", P6_RANGE),
    "p10": _Periods("year", P10_RANGE),
    "b43": _Periods("year", B43_RANGE),
}


def _refetch(download: Callable[..., list[str]], periods: list[str]) -> Callable[..., list[str]]:
    """Download ``periods`` again, removing each saved file only when its turn comes.

    A later call carries on from the period that failed, so a retry repeats no download.
    """
    todo = list(periods)
    fetched: list[str] = []

    def ingest(folder: Path, *, session: requests.Session | None) -> list[str]:
        while todo:
            (folder / f"{todo[0]}.parquet").unlink(missing_ok=True)
            fetched.extend(download(folder, start=todo[0], end=todo[0], session=session))
            todo.pop(0)
        return fetched

    return ingest


def _downloader(
    name: str, *, start_year: int | None, end_year: int | None, force: bool
) -> Callable[..., list[str]]:
    """The source's ingest function, limited to the years and forced as asked."""
    download = _SOURCES[name]
    if name == "airports" and force:
        return partial(download, refresh=True)
    periods = _PERIODS.get(name)
    if periods is None:
        return download
    start = None if start_year is None else periods.first.format(start_year)
    end = None if end_year is None else periods.last.format(end_year)
    if not force:
        return partial(download, start=start, end=end)
    wanted = (start or periods.default[0], end or periods.default[1])
    return _refetch(download, resolve(periods.kind, periods.default, wanted))


def _recorded(folder: Path) -> dict[str, tuple[object, int | None]]:
    """Each recorded period with its file's modification time, so that a rewrite shows."""
    state = {}
    for period, record in read_manifest(folder).items():
        path = folder / record.file
        state[period] = (record, path.stat().st_mtime_ns if path.is_file() else None)
    return state


def _ingest_source(
    name: str,
    ingest: Callable[..., list[str]],
    folder: Path,
    *,
    session: requests.Session | None,
) -> list[str]:
    """Run one source, retrying network and bad-response errors; print and return the result."""
    before = _recorded(folder)
    for attempt in range(1, ATTEMPTS + 1):
        try:
            returned = ingest(folder, session=session)
            break
        except (requests.RequestException, RuntimeError, zipfile.BadZipFile) as exc:
            if attempt == ATTEMPTS:
                raise
            print(f"{name}: attempt {attempt} failed ({_describe(exc)}); retrying ...", flush=True)
            time.sleep(2**attempt)
    after = _recorded(folder)
    # A retry skips what a failed attempt already saved, so its return alone is incomplete.
    saved = {period for period, state in after.items() if before.get(period) != state}
    fetched = sorted(saved.union(returned))
    reused = len(after.keys() - set(fetched))
    print(f"{name}: {len(fetched)} downloaded, {reused} reused", flush=True)
    return fetched


def run_all(
    source: str | None = None,
    *,
    raw_folder: Path | None = None,
    session: requests.Session | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    force: bool = False,
) -> dict[str, list[str]]:
    """Ingest ``source``, or every source when it is None; return the periods fetched by source.

    Each source writes to ``raw_folder / name``. The custom source reads its CSV from its own
    folder and reconverts it on every run. An unknown ``source`` raises ``ValueError``.

    ``start_year`` and ``end_year`` limit the periods of a named source; the one not given stays
    at the source's default. They raise ``ValueError`` for a source without periods. ``force``
    downloads again what is already on disk.

    A network or bad-response error is tried ``ATTEMPTS`` times. A source that fails does not
    stop the later ones; ``IngestError`` is raised once all have run.
    """
    if source is not None and source not in _SOURCES:
        raise ValueError(f"Unknown source {source!r}; expected one of {list(_SOURCES)}")
    if (start_year, end_year) != (None, None) and source not in _PERIODS:
        raise ValueError(
            f"A start or end year needs a source with periods: {list(_PERIODS)}, not {source!r}"
        )
    root = raw_dir() if raw_folder is None else raw_folder
    names = _SOURCES if source is None else [source]
    fetched: dict[str, list[str]] = {}
    failures: dict[str, Exception] = {}
    for name in names:
        try:
            ingest = _downloader(name, start_year=start_year, end_year=end_year, force=force)
            fetched[name] = _ingest_source(name, ingest, root / name, session=session)
        except Exception as exc:
            failures[name] = exc
            print(f"{name}: failed: {_describe(exc)}", flush=True)
    if failures:
        cause = ExceptionGroup("ingestion source failures", list(failures.values()))
        raise IngestError(failures, fetched) from cause
    return fetched
