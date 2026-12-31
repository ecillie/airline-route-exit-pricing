"""Run every ingestion source in order, or one named source."""

import logging
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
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
from .common.manifest import read_manifest
from .common.periods import Kind, resolve
from .common.volume_sync import publish_period
from .custom.schema import PERIOD as CBD_PERIOD
from .db1b.download import DEFAULT_RANGE as DB1B_RANGE
from .gdp.download import source_url as gdp_url
from .on_time.download import default_range as on_time_range
from .on_time.publish import publish_on_time
from .p6.download import DEFAULT_RANGE as P6_RANGE
from .p10.download import DEFAULT_RANGE as P10_RANGE
from .p12.download import DEFAULT_RANGE as P12_RANGE
from .t100.download import DEFAULT_RANGE as T100_RANGE
from .t100_mark.download import DEFAULT_RANGE as T100_MARK_RANGE
from .thesis_construction.download import INPUTS, RETRYABLE, raise_input_failures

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


def _wanted_periods(name: str, *, start_year: int | None, end_year: int | None) -> list[str]:
    """The periods a run of ``name`` covers; the custom source and the runner have none."""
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
        wanted = _wanted_periods(name, start_year=start_year, end_year=end_year)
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


def _publish_periods(
    volume: storage.Files,
    name: str,
    uploaded: list[str],
    *,
    wanted: list[str],
    session: requests.Session | None,
    force: bool,
) -> list[str]:
    """Upload each wanted period of ``name`` that the volume lacks; return the periods reused.

    A published period is downloaded again and replaced with ``force``, or when it is a GDP file
    of another as-of date. Like ``publish_on_time``, each period is added to ``uploaded`` once it
    is published and is then left alone, so a repeated call carries on from the one that failed.
    """
    published = set(storage.published_periods(volume, name))
    for period in wanted:
        if period in uploaded:
            continue
        if period in published and not force:
            if name != "gdp":
                continue
            if storage.read_record(volume, volume_dir(name, period)).url == gdp_url():
                continue
        bounds = {"start": period, "end": period} if name in _PERIODS else {}
        download = partial(_SOURCES[name], session=session, **bounds)
        publish_period(volume, name, period, download, overwrite=period in published)
        uploaded.append(period)
    return sorted(published - set(uploaded))


def _publish_custom(volume: storage.Files, folder: Path, uploaded: list[str]) -> list[str]:
    """Publish the CBD CSV in ``folder``, converted in a temporary folder; return what was reused.

    The volume copy is replaced when its data differs from the conversion. Without the CSV, a
    published period is reused and an unpublished one raises ``FileNotFoundError``.
    """
    csv_path = folder / CBD_CSV_NAME
    published = CBD_PERIOD in storage.published_periods(volume, "custom")
    target = volume_dir("custom", CBD_PERIOD)
    if not csv_path.is_file():
        if not published:
            raise FileNotFoundError(f"No CBD distances CSV; expected it at {csv_path}")
        logger.info("No CBD distances CSV; keeping the volume copy")
        return [CBD_PERIOD]
    with tempfile.TemporaryDirectory() as temporary:
        converted = Path(temporary)
        custom.ingest_custom(csv_path, converted)
        # The recorded url is relative to the temporary folder, so give the plain name.
        record = replace(read_manifest(converted)[CBD_PERIOD], url=CBD_CSV_NAME)
        if published and storage.read_record(volume, target).sha256 == record.sha256:
            return [CBD_PERIOD]
        storage.upload_data_file(
            volume, converted / record.file, record, target, overwrite=published
        )
    uploaded.append(CBD_PERIOD)
    return []


def _publish_source(
    volume: storage.Files,
    name: str,
    folder: Path,
    *,
    start_year: int | None,
    end_year: int | None,
    session: requests.Session | None,
    force: bool,
) -> list[str]:
    """Publish ``name`` to the volume with the usual retries; return the periods uploaded."""
    uploaded: list[str] = []
    if name == "on_time":
        start, end = _year_bounds(_PERIODS[name], start_year, end_year)
        publish = partial(
            publish_on_time,
            volume,
            uploaded,
            start=start,
            end=end,
            session=session,
            force=force,
        )
    elif name == "custom":
        publish = partial(_publish_custom, volume, folder, uploaded)
    else:
        wanted = _wanted_periods(name, start_year=start_year, end_year=end_year)
        publish = partial(
            _publish_periods,
            volume,
            name,
            uploaded,
            wanted=wanted,
            session=session,
            force=force,
        )
    reused = _with_retries(publish)
    _log_counts(len(uploaded), len(reused))
    return sorted(uploaded)


def _publish_thesis(volume: storage.Files, *, session: requests.Session | None) -> list[str]:
    """Publish the thesis periods of every input that the volume lacks.

    Each input has the usual retries, and one that fails does not stop the others. Returns the
    periods uploaded as ``source/period``.
    """
    fetched: list[str] = []
    reused = 0
    failures: dict[str, Exception] = {}
    for name, periods in INPUTS.items():
        uploaded: list[str] = []
        publish = partial(
            _publish_periods,
            volume,
            name,
            uploaded,
            wanted=periods,
            session=session,
            force=False,
        )
        try:
            _with_retries(publish)
        except Exception as exc:
            failures[name] = exc
        else:
            # Not what _publish_periods returns, which counts periods the thesis does not need.
            reused += len(periods) - len(uploaded)
            fetched.extend(f"{name}/{period}" for period in uploaded)
    if failures:
        raise_input_failures(failures)
    _log_counts(len(fetched), reused)
    return sorted(fetched)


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

    ``thesis_construction`` runs only when named: it covers the periods the thesis needs from its
    inputs and returns them as ``source/period``. It does not take ``force``. Without a volume it
    writes to the folders of its inputs.

    Every other source writes to ``raw_folder / name``. The custom source reads its CSV from its own
    folder; without a volume it reconverts it on every run, and without the CSV it keeps the
    Parquet already there. An unknown ``source`` raises ``ValueError``.

    ``start_year`` and ``end_year`` limit the periods of a named source; the one not given stays
    at the source's default. They raise ``ValueError`` for a source without periods. ``force``
    downloads again what is already on disk.

    With ``volume``, every source keeps nothing it downloads or
    converts under ``raw_folder`` and ignores such files already there: each period the volume
    lacks is downloaded into a temporary folder, uploaded and deleted before the next one starts.
    With ``force`` published periods are downloaded again and replaced, and one whose download
    fails keeps its volume copy. ``gdp`` is also replaced when its published file is for another
    as-of date. The periods returned are those uploaded.

    With ``volume``, ``custom`` converts its CSV in a temporary folder and uploads it when the
    volume lacks it or has other data; ``force`` changes nothing here. The CSV is left as it is
    and is not uploaded. Without the CSV the volume copy is kept.

    With ``volume``, ``thesis_construction`` publishes each input the same way, limited to the
    periods the thesis needs. An input that fails does not stop the others, and the error names
    each failed input.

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
                if volume is None:
                    ingest = _downloader(
                        name, start_year=start_year, end_year=end_year, force=force
                    )
                    fetched[name] = _ingest_source(name, ingest, root / name, session=session)
                elif name == RUNNER:
                    fetched[name] = _publish_thesis(volume, session=session)
                else:
                    fetched[name] = _publish_source(
                        volume,
                        name,
                        root / name,
                        start_year=start_year,
                        end_year=end_year,
                        session=session,
                        force=force,
                    )
            except Exception as exc:
                # Debug, because the raised IngestError already shows the failure.
                logger.debug("failed: %s", _describe(exc), exc_info=True)
                failures[name] = exc
    if failures:
        cause = ExceptionGroup("ingestion source failures", list(failures.values()))
        raise IngestError(failures, fetched) from cause
    return fetched
