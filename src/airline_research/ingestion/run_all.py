"""Run every ingestion source in order, or one named source."""

import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import requests

from ..util.paths import raw_dir
from . import airports, b43, custom, db1b, on_time, p6, p10, p12, t100
from .common.manifest import read_manifest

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
) -> dict[str, list[str]]:
    """Ingest ``source``, or every source when it is None; return the periods fetched by source.

    Each source writes to ``raw_folder / name``. The custom source reads its CSV from its own
    folder and reconverts it on every run. An unknown ``source`` raises ``ValueError``.

    A network or bad-response error is tried ``ATTEMPTS`` times. A source that fails does not
    stop the later ones; ``IngestError`` is raised once all have run.
    """
    sources: dict[str, Callable[..., list[str]]] = {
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
    if source is not None and source not in sources:
        raise ValueError(f"Unknown source {source!r}; expected one of {list(sources)}")
    root = raw_dir() if raw_folder is None else raw_folder
    names = sources if source is None else [source]
    fetched: dict[str, list[str]] = {}
    failures: dict[str, Exception] = {}
    for name in names:
        try:
            fetched[name] = _ingest_source(name, sources[name], root / name, session=session)
        except Exception as exc:
            failures[name] = exc
            print(f"{name}: failed: {_describe(exc)}", flush=True)
    if failures:
        cause = ExceptionGroup("ingestion source failures", list(failures.values()))
        raise IngestError(failures, fetched) from cause
    return fetched
