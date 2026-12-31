"""Keep one source's local raw folder and its folder in the shared volume in step.

``restore`` runs before a source downloads and ``publish`` after it. Neither deletes anything in
the volume. A period whose local and volume data differ stops the step before anything changes,
unless the period is forced.
``publish_period`` downloads one period and publishes it without keeping a local copy.
"""

import logging
import tempfile
from collections.abc import Callable, Collection
from pathlib import Path

from airline_research import storage
from airline_research.ingestion.common.manifest import (
    PeriodRecord,
    _sha256,
    read_manifest,
    record_period,
)
from airline_research.util.paths import on_time_volume_dir, volume_dir

logger = logging.getLogger(__name__)


class VolumeMismatchError(ValueError):
    """A period's local data differs from the copy in the volume."""


def _volume_folder(source: str, period: str) -> str:
    return on_time_volume_dir(period) if source == "on_time" else volume_dir(source, period)


def _local_file(folder: Path, records: dict[str, PeriodRecord], period: str) -> Path:
    record = records.get(period)
    return folder / (record.file if record else f"{period}.parquet")


def _check_match(files: storage.Files, source: str, period: str, data: Path) -> None:
    remote = storage.read_record(files, _volume_folder(source, period)).sha256
    local = _sha256(data)
    if local != remote:
        # The custom source is compared only without its CSV, and --force does nothing then.
        remedy = (
            "restore the CBD CSV and run ingest again"
            if source == "custom"
            else "--force replaces the volume copy"
        )
        raise VolumeMismatchError(
            f"{source} {period}: the local file has SHA-256 {local}, but the volume has "
            f"{remote}; {remedy}"
        )


def restore(
    files: storage.Files,
    source: str,
    folder: Path,
    *,
    skip: Collection[str] = (),
    periods: Collection[str] | None = None,
) -> list[str]:
    """Bring the published periods of ``source`` that are missing locally into ``folder``.

    With ``periods``, only those are compared or restored, the volume is not listed, and one that
    is not published raises ``NotFound``.

    Every period both on disk and published is compared first, so ``VolumeMismatchError`` is
    raised before anything changes. Periods in ``skip`` are neither compared nor restored.
    Returns the restored periods, sorted.
    """
    if periods is None:
        periods = storage.published_periods(files, source)
    selected = sorted(set(periods).difference(skip))
    records = read_manifest(folder)
    wanted = []
    for period in selected:
        data = _local_file(folder, records, period)
        if data.is_file():
            _check_match(files, source, period, data)
        if period not in records or not data.is_file():
            wanted.append(period)
    for period in wanted:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temporary:
            record = storage.download_data_file(
                files, _volume_folder(source, period), Path(temporary)
            )
            record_period(
                folder,
                period,
                Path(temporary) / storage.DATA_NAME,
                rows=record.rows,
                url=record.url,
                downloaded_at=record.downloaded_at,
                source_sha256=record.source_sha256,
            )
        logger.info("Restored %s %s from the volume", source, period)
    return wanted


def publish(
    files: storage.Files, source: str, folder: Path, *, forced: Collection[str] = ()
) -> list[str]:
    """Upload the periods of ``source`` in ``folder`` that the volume lacks.

    A period in ``forced`` replaces its volume copy. A published period that is not forced is left
    alone when its data matches; when it differs, ``VolumeMismatchError`` is raised before
    anything is uploaded. Returns the uploaded periods, sorted.
    """
    published = set(storage.published_periods(files, source))
    wanted = []
    for period, record in sorted(read_manifest(folder).items()):
        data = folder / record.file
        if not data.is_file():
            continue
        if period in published and period not in forced:
            _check_match(files, source, period, data)
        else:
            wanted.append((period, data, record))
    for period, data, record in wanted:
        storage.upload_data_file(
            files, data, record, _volume_folder(source, period), overwrite=period in forced
        )
    return [period for period, _, _ in wanted]


def publish_period(
    files: storage.Files,
    source: str,
    period: str,
    download: Callable[[Path], object],
    *,
    overwrite: bool = False,
) -> None:
    """Download one period of ``source`` into a temporary folder and publish it in the volume.

    ``download`` is given the folder and must leave ``period`` in its manifest. The folder is
    removed before this returns or raises. A published period raises ``FileExistsError`` unless
    ``overwrite`` is true.
    """
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        download(folder)
        record = read_manifest(folder)[period]
        storage.upload_data_file(
            files,
            folder / record.file,
            record,
            _volume_folder(source, period),
            overwrite=overwrite,
        )
