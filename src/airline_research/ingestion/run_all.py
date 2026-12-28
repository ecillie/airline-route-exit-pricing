"""Run every ingestion source in order, or one named source."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import requests

from .. import storage
from ..util.log import log_context
from ..util.paths import raw_dir, volume_dir
from . import (
    airports,
    b43,
    custom,
    db1b,
    gdp,
    jet_fuel,
    on_time,
    p6,
    p10,
    p12,
    t100,
    t100_mark,
    thesis_construction,
)
from .airports.download import PERIOD as AIRPORTS_PERIOD
from .b43.download import DEFAULT_RANGE as B43_RANGE
from .common import volume_sync
from .common.manifest import read_manifest
from .common.periods import Kind, resolve
from .custom.schema import PERIOD as CBD_PERIOD
from .db1b.download import DEFAULT_RANGE as DB1B_RANGE
from .on_time.download import default_range as on_time_range
from .on_time.publish import publish_on_time
from .p6.download import DEFAULT_RANGE as P6_RANGE
from .p10.download import DEFAULT_RANGE as P10_RANGE
from .p12.download import DEFAULT_RANGE as P12_RANGE
from .t100.download import DEFAULT_RANGE as T100_RANGE
from .t100_mark.download import DEFAULT_RANGE as T100_MARK_RANGE
from .thesis_construction.download import INPUTS, RETRYABLE

logger = logging.getLogger(__name__)

CBD_CSV_NAME = "airport_cbd_distances.csv"
ATTEMPTS = 3
# Downloads the inputs of other sources, so it runs only when named.
RUNNER = "thesis_construction"
# Sources that keep one file and have no option to download it again.
SINGLE_FILE = ("gdp", "jet_fuel")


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
        record = read_manifest(folder).get(CBD_PERIOD)
        if record is not None and (folder / record.file).is_file():
            logger.info("No CBD distances CSV; keeping %s", record.file)
            return []
        raise FileNotFoundError(f"No CBD distances CSV; expected it at {csv_path}")
    return [custom.ingest_custom(csv_path, folder)]


_SOURCES: dict[str, Callable[..., list[str]]] = {
    "on_time": on_time.download_on_time,
    "t100": t100.download_t100,
    "t100_mark": t100_mark.download_t100_mark,
    "db1b": db1b.download_db1b,
    "p12": p12.download_p12,
    "p6": p6.download_p6,
    "p10": p10.download_p10,
    "b43": b43.download_b43,
    "airports": airports.download_master,
    "gdp": gdp.download_gdp,
    "jet_fuel": jet_fuel.download_jet_fuel,
    "custom": _ingest_custom,
    RUNNER: thesis_construction.download_thesis_construction,
}


@dataclass(frozen=True, slots=True)
class _Periods:
    """How a source that downloads by period names the first and last period of a year."""

    kind: Kind
    # None for On-Time, whose range ends at the current month.
    default: tuple[str, str] | None
    first: str = "{}"
    last: str = "{}"


_PERIODS = {
    "on_time": _Periods("month", None, "{}-01", "{}-12"),
    "t100": _Periods("year", T100_RANGE),
    "t100_mark": _Periods("year", T100_MARK_RANGE),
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


def _replace(name: str, download: Callable[..., list[str]]) -> Callable[..., list[str]]:
    """Remove the source's one saved file, then download it."""

    def ingest(folder: Path, *, session: requests.Session | None) -> list[str]:
        (folder / f"{name}.parquet").unlink(missing_ok=True)
        return download(folder, session=session)

    return ingest


def _year_bounds(
    periods: _Periods, start_year: int | None, end_year: int | None
) -> tuple[str | None, str | None]:
    """The first and last period asked for; None where the source's default applies."""
    start = None if start_year is None else periods.first.format(start_year)
    end = None if end_year is None else periods.last.format(end_year)
    return start, end


def _forced_periods(name: str, *, start_year: int | None, end_year: int | None) -> list[str]:
    """The periods a forced run of ``name`` downloads again; the custom source has none."""
    if name == "airports":
        return [AIRPORTS_PERIOD]
    if name in SINGLE_FILE:
        return [name]
    periods = _PERIODS.get(name)
    if periods is None:
        return []
    start, end = _year_bounds(periods, start_year, end_year)
    default = periods.default or on_time_range()
    wanted = (start or default[0], end or default[1])
    return resolve(periods.kind, default, wanted)


def _downloader(
    name: str, *, start_year: int | None, end_year: int | None, force: bool
) -> Callable[..., list[str]]:
    """The source's ingest function, limited to the years and forced as asked."""
    download = _SOURCES[name]
    if name == "airports" and force:
        return partial(download, refresh=True)
    if name in SINGLE_FILE and force:
        return _replace(name, download)
    periods = _PERIODS.get(name)
    if periods is None:
        return download
    if force:
        wanted = _forced_periods(name, start_year=start_year, end_year=end_year)
        return _refetch(download, wanted)
    start, end = _year_bounds(periods, start_year, end_year)
    return partial(download, start=start, end=end)


def _recorded(name: str, folder: Path) -> dict[str, tuple[object, int | None]]:
    """The source's recorded periods, so that a rewrite shows.

    The runner keeps nothing itself, so its periods are the ones it needs from its inputs.
    """
    if name != RUNNER:
        return _folder_state(folder)
    return {
        f"{source}/{period}": state
        for source, periods in INPUTS.items()
        for period, state in _folder_state(folder.parent / source).items()
        if period in periods
    }


def _folder_state(folder: Path) -> dict[str, tuple[object, int | None]]:
    """Each recorded period of ``folder`` with its file's modification time."""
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
    """Run one source, retrying network and bad-response errors; log and return the result."""
    before = _recorded(name, folder)
    returned = _with_retries(partial(ingest, folder, session=session))
    after = _recorded(name, folder)
    # A retry skips what a failed attempt already saved, so its return alone is incomplete.
    saved = {period for period, state in after.items() if before.get(period) != state}
    fetched = sorted(saved.union(returned))
    _log_counts(len(fetched), len(after.keys() - set(fetched)))
    return fetched


def _with_retries[T](attempted: Callable[[], T]) -> T:
    """Call ``attempted``, trying again after a network or bad-response error."""
    for attempt in range(1, ATTEMPTS):
        try:
            return attempted()
        except RETRYABLE as exc:
            logger.info("attempt %d failed (%s); retrying ...", attempt, _describe(exc))
            time.sleep(2**attempt)
    return attempted()


def _log_counts(downloaded: int, reused: int) -> None:
    logger.info(
        "%d downloaded, %d reused",
        downloaded,
        reused,
        extra={"downloaded": downloaded, "reused": reused},
    )


def _publish_on_time(
    volume: storage.Files,
    *,
    start_year: int | None,
    end_year: int | None,
    session: requests.Session | None,
    force: bool,
) -> list[str]:
    """Publish On-Time to the volume, retrying as every source does; return the months uploaded."""
    start, end = _year_bounds(_PERIODS["on_time"], start_year, end_year)
    uploaded: list[str] = []
    reused = _with_retries(
        partial(
            publish_on_time,
            volume,
            uploaded,
            start=start,
            end=end,
            session=session,
            force=force,
        )
    )
    _log_counts(len(uploaded), len(reused))
    return sorted(uploaded)


def _volume_sources(name: str) -> list[str]:
    """The source folders that running ``name`` syncs with the volume."""
    return list(INPUTS) if name == RUNNER else [name]


def _rewritten(
    folder: Path, before: dict[str, tuple[object, int | None]], periods: list[str]
) -> list[str]:
    """Those of ``periods`` whose file has been written since ``before`` was taken."""
    after = _folder_state(folder)
    return [
        period
        for period in periods
        if period in after and after[period][1] is not None and after[period] != before.get(period)
    ]


def _replace_published(
    volume: storage.Files, source: str, folder: Path, periods: list[str]
) -> None:
    """Upload ``periods`` over their volume copies, without comparing any other period."""
    records = read_manifest(folder)
    for period in periods:
        record = records[period]
        storage.upload_data_file(
            volume, folder / record.file, record, volume_dir(source, period), overwrite=True
        )


def _differing_from_volume(volume: storage.Files, folder: Path) -> list[str]:
    """The CBD period, if it is published with data other than what ``folder`` records."""
    if CBD_PERIOD not in storage.published_periods(volume, "custom"):
        return []
    published = storage.read_record(volume, volume_dir("custom", CBD_PERIOD))
    return [] if read_manifest(folder)[CBD_PERIOD].sha256 == published.sha256 else [CBD_PERIOD]


def _sync_source(
    name: str,
    ingest: Callable[..., list[str]],
    root: Path,
    *,
    session: requests.Session | None,
    volume: storage.Files,
    forced: list[str],
) -> list[str]:
    """Run one source between restoring its folders from the volume and publishing them."""
    sources = _volume_sources(name)
    # A present CBD CSV decides the data, so the volume copy is neither restored nor compared.
    from_csv = name == "custom" and (root / name / CBD_CSV_NAME).is_file()
    skip = [CBD_PERIOD] if from_csv else forced
    for source in sources:
        volume_sync.restore(volume, source, root / source, skip=skip)
    before = {source: _folder_state(root / source) for source in sources}
    try:
        fetched = _ingest_source(name, ingest, root / name, session=session)
    except Exception:
        # What a forced run has already downloaded again must not differ from the volume.
        for source in sources:
            renewed = _rewritten(root / source, before[source], forced)
            _replace_published(volume, source, root / source, renewed)
        raise
    if from_csv:
        forced = _differing_from_volume(volume, root / name)
    for source in sources:
        renewed = _rewritten(root / source, before[source], forced)
        volume_sync.publish(volume, source, root / source, forced=renewed)
    return fetched


def run_all(
    source: str | None = None,
    *,
    raw_folder: Path | None = None,
    session: requests.Session | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    force: bool = False,
    volume: storage.Files | None = None,
) -> dict[str, list[str]]:
    """Ingest ``source``, or every source when it is None; return the periods fetched by source.

    ``thesis_construction`` runs only when named: it writes to the folders of its inputs and
    returns its periods as ``source/period``. It does not take ``force``.

    Every other source writes to ``raw_folder / name``. The custom source reads its CSV from its own
    folder and reconverts it on every run; without the CSV it keeps the Parquet already there.
    An unknown ``source`` raises ``ValueError``.

    ``start_year`` and ``end_year`` limit the periods of a named source; the one not given stays
    at the source's default. They raise ``ValueError`` for a source without periods. ``force``
    downloads again what is already on disk.

    With ``volume``, ``on_time`` keeps nothing under ``raw_folder``: each month the volume lacks
    is downloaded, uploaded and deleted before the next one starts; with ``force`` published
    months are downloaded again and replaced. Every other source first restores the periods
    published there that are missing on disk, then publishes those the volume lacks; with
    ``force`` what was downloaded again replaces the volume copy. ``thesis_construction`` does
    this for the folders of its inputs. With the CBD CSV present, its conversion replaces a
    differing volume copy without ``force``; the CSV itself is not uploaded.

    A network or bad-response error is tried ``ATTEMPTS`` times. A source that fails does not
    stop the later ones; ``IngestError`` is raised once all have run.
    """
    if source is not None and source not in _SOURCES:
        raise ValueError(f"Unknown source {source!r}; expected one of {list(_SOURCES)}")
    if (start_year, end_year) != (None, None) and source not in _PERIODS:
        raise ValueError(
            f"A start or end year needs a source with periods: {list(_PERIODS)}, not {source!r}"
        )
    if force and source == RUNNER:
        raise ValueError(f"{RUNNER} cannot be forced; force one of its inputs: {list(INPUTS)}")
    root = raw_dir() if raw_folder is None else raw_folder
    names = [name for name in _SOURCES if name != RUNNER] if source is None else [source]
    fetched: dict[str, list[str]] = {}
    failures: dict[str, Exception] = {}
    for name in names:
        with log_context(service="ingestion", service_type=name):
            try:
                if volume is not None and name == "on_time":
                    fetched[name] = _publish_on_time(
                        volume,
                        start_year=start_year,
                        end_year=end_year,
                        session=session,
                        force=force,
                    )
                    continue
                ingest = _downloader(name, start_year=start_year, end_year=end_year, force=force)
                if volume is None:
                    fetched[name] = _ingest_source(name, ingest, root / name, session=session)
                    continue
                forced = (
                    _forced_periods(name, start_year=start_year, end_year=end_year) if force else []
                )
                fetched[name] = _sync_source(
                    name, ingest, root, session=session, volume=volume, forced=forced
                )
            except Exception as exc:
                # Debug, because the raised IngestError already shows the failure.
                logger.debug("failed: %s", _describe(exc), exc_info=True)
                failures[name] = exc
    if failures:
        cause = ExceptionGroup("ingestion source failures", list(failures.values()))
        raise IngestError(failures, fetched) from cause
    return fetched
