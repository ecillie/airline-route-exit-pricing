"""Upload and download a data file and its record in the shared Databricks volume.

The layout and the record are described in ``docs/shared-raw-data.md``. ``record.json`` is
written last, so its presence marks a period as published. Nothing is deleted from the volume.
"""

import contextlib
import hashlib
import io
import json
import logging
import os
import tempfile
from collections.abc import Iterable
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any, BinaryIO, Protocol, Self

from databricks.sdk.errors import NotFound
from databricks.sdk.service.files import DirectoryEntry

from airline_research.ingestion.common.manifest import PeriodRecord, _sha256
from airline_research.util.paths import VOLUME_ROOT, on_time_volume_dir, volume_dir

DATA_NAME = "data.parquet"
RECORD_NAME = "record.json"

logger = logging.getLogger(__name__)


class Download(Protocol):
    @property
    def contents(self) -> BinaryIO | None: ...


class Files(Protocol):
    """The part of ``WorkspaceClient().files`` used here."""

    def upload(self, file_path: str, contents: BinaryIO, *, overwrite: bool) -> object: ...

    def download(self, file_path: str) -> Download: ...

    def list_directory_contents(self, directory_path: str) -> Iterable[DirectoryEntry]: ...


class ChecksumError(ValueError):
    """A data file's SHA-256 differs from the one in its record."""


class VolumeAccessError(RuntimeError):
    """The Databricks volume could not be read."""

    @classmethod
    def from_error(
        cls,
        error: Exception,
        *,
        profile: str | None,
        not_done: str,
        stay_local: str | None = None,
    ) -> Self:
        """The error for a read that failed with ``error``, with how to log in to ``profile``.

        ``not_done`` says what the failure prevented, and ``stay_local`` how to do without the
        volume, when there is a way.
        """
        login = "databricks auth login" + (f" --profile {profile}" if profile else "")
        local = f"; {stay_local}" if stay_local else ""
        return cls(
            f"Cannot read {VOLUME_ROOT}, so {not_done}. If the login has expired, run `{login}`"
            f"{local}. Databricks said: {error}"
        )


def _open_remote(files: Files, path: str) -> BinaryIO:
    contents = files.download(path).contents
    if contents is None:
        raise OSError(f"The download of {path} returned no contents")
    return contents


def _copy_and_hash(source: BinaryIO, target: BinaryIO | None = None) -> str:
    digest = hashlib.sha256()
    while chunk := source.read(1024 * 1024):
        digest.update(chunk)
        if target is not None:
            target.write(chunk)
    return digest.hexdigest()


def _check(actual: str, expected: str, subject: str) -> None:
    if actual != expected:
        raise ChecksumError(f"{subject} has SHA-256 {actual}, but its record has {expected}")


def _read_checked(files: Files, path: str, sha256: str, target: BinaryIO | None = None) -> None:
    """Read ``path`` whole, into ``target`` if given; ``ChecksumError`` unless it has ``sha256``."""
    with _open_remote(files, path) as stream:
        _check(_copy_and_hash(stream, target), sha256, path)


def _upload_with_record(
    files: Files, data: Path, folder: str, fields: dict[str, Any], *, overwrite_record: bool
) -> None:
    """Replace the data in ``folder``, read it back, then write ``fields`` as its record.

    Data read back with another SHA-256 than ``fields["sha256"]`` raises ``ChecksumError``, and
    no record is written.
    """
    data_path = f"{folder}/{DATA_NAME}"
    with data.open("rb") as handle:
        files.upload(data_path, handle, overwrite=True)
    _read_checked(files, data_path, fields["sha256"])
    payload = json.dumps(fields, indent=2, sort_keys=True) + "\n"
    files.upload(
        f"{folder}/{RECORD_NAME}", io.BytesIO(payload.encode()), overwrite=overwrite_record
    )


def _is_published(files: Files, record_path: str) -> bool:
    try:
        contents = _open_remote(files, record_path)
    except NotFound:
        return False
    contents.close()
    return True


def _check_folder(folder: str, period: str) -> None:
    """Refuse a folder that is not the one ``period`` belongs in."""
    source = folder.removeprefix(f"{VOLUME_ROOT}/").partition("/")[0]
    if source not in ("", ".", "..", "on_time") and folder == volume_dir(source, period):
        return
    with contextlib.suppress(ValueError):
        if folder == on_time_volume_dir(period):
            return
    raise ValueError(f"{folder} is not a volume folder of period {period!r}")


def _read_payload(files: Files, folder: str) -> tuple[bytes, dict[str, Any]]:
    """The bytes of the record in ``folder``, and the fields they hold."""
    with _open_remote(files, f"{folder}/{RECORD_NAME}") as stream:
        payload = stream.read()
    return payload, json.loads(payload)


def read_record(files: Files, folder: str) -> PeriodRecord:
    """Return the record in ``folder`` without downloading its data.

    An unpublished period raises ``NotFound``.
    """
    _, fields = _read_payload(files, folder)
    return PeriodRecord(**fields)


def _partitions(files: Files, folder: str, prefix: str) -> list[str]:
    """The values of the ``prefix`` folders in ``folder``; a missing folder has none."""
    try:
        entries = list(files.list_directory_contents(folder))
    except NotFound:
        return []
    return [
        entry.name.removeprefix(prefix)
        for entry in entries
        if entry.is_directory and entry.name and entry.name.startswith(prefix)
    ]


def _with_record(files: Files, folders: dict[str, str]) -> list[str]:
    """The periods in ``folders``, a folder by period, whose folder has a record, sorted."""
    return sorted(
        period
        for period, folder in folders.items()
        if _is_published(files, f"{folder}/{RECORD_NAME}")
    )


def _on_time_folders(files: Files) -> dict[str, str]:
    """Each On-Time month that has a folder, as ``YYYY-MM``, with that folder."""
    root = f"{VOLUME_ROOT}/on_time"
    folders = {}
    for year in _partitions(files, root, "year="):
        for month in _partitions(files, f"{root}/year={year}", "month="):
            period = f"{year}-{month}"
            with contextlib.suppress(ValueError):
                folders[period] = on_time_volume_dir(period)
    return folders


def published_periods(files: Files, source: str) -> list[str]:
    """The periods of ``source`` that have a record, sorted.

    A source with no folder has none. On-Time periods are months, given as ``YYYY-MM``.
    """
    if source == "on_time":
        folders = _on_time_folders(files)
    else:
        periods = _partitions(files, f"{VOLUME_ROOT}/{source}", "period=")
        folders = {period: volume_dir(source, period) for period in periods}
    return _with_record(files, folders)


def upload_data_file(
    files: Files,
    data: Path,
    record: PeriodRecord,
    folder: str,
    *,
    overwrite: bool = False,
) -> PeriodRecord:
    """Publish ``data`` and ``record`` in ``folder`` and return the record as published.

    ``folder`` must be the volume folder of ``record.period``, or ``ValueError`` is raised before
    anything is written.

    The data is read back and checked before the record is written. A period that has a record
    raises ``FileExistsError`` unless ``overwrite`` is true. Data without a record, left by an
    interrupted upload, is replaced. A ``ChecksumError`` means that no record was written; after
    an ``overwrite``, the earlier record then no longer matches the data and downloads refuse it.
    """
    _check_folder(folder, record.period)
    record_path = f"{folder}/{RECORD_NAME}"
    published = replace(record, file=DATA_NAME)
    _check(_sha256(data), published.sha256, str(data))
    if not overwrite and _is_published(files, record_path):
        raise FileExistsError(f"{record_path} already exists; pass overwrite=True to replace it")
    _upload_with_record(files, data, folder, asdict(published), overwrite_record=overwrite)
    logger.info("Uploaded %s to %s", published.period, folder)
    return published


def download_data_file(files: Files, folder: str, destination: Path) -> PeriodRecord:
    """Write ``data.parquet`` and ``record.json`` from ``folder`` into ``destination``.

    Local files are put in place only when the data matches the record's checksum; otherwise
    ``ChecksumError`` is raised. A period without a record raises ``NotFound``.
    """
    payload, fields = _read_payload(files, folder)
    record = PeriodRecord(**fields)
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        data = Path(temporary) / DATA_NAME
        with data.open("wb") as target:
            _read_checked(files, f"{folder}/{DATA_NAME}", record.sha256, target)
        record_file = Path(temporary) / RECORD_NAME
        record_file.write_bytes(payload)
        os.replace(data, destination / DATA_NAME)
        os.replace(record_file, destination / RECORD_NAME)
    logger.info("Downloaded %s to %s", record.period, destination)
    return record
