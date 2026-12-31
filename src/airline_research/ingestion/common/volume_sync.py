"""Move one source's periods between a temporary local folder and the shared volume.

``restore`` downloads named periods from the volume into a folder.
``publish_period`` downloads one period and publishes it without keeping a local copy.
Neither deletes anything in the volume.
"""

import logging
import tempfile
from collections.abc import Callable, Collection
from pathlib import Path

from airline_research import storage
from airline_research.ingestion.common.manifest import read_manifest, record_period
from airline_research.util.paths import on_time_volume_dir, volume_dir

logger = logging.getLogger(__name__)


def _volume_folder(source: str, period: str) -> str:
    return on_time_volume_dir(period) if source == "on_time" else volume_dir(source, period)


def restore(
    files: storage.Files, source: str, folder: Path, *, periods: Collection[str]
) -> list[str]:
    """Download the named ``periods`` of ``source`` from the volume into ``folder``.

    Each period is checked against its record's SHA-256 and recorded in the manifest, replacing
    one already there. The volume is not listed, and a period that is not published raises
    ``NotFound``. Returns the restored periods, sorted.
    """
    wanted = sorted(set(periods))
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
