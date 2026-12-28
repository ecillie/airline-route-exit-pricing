"""Upload and download a data file and its record in the shared Databricks volume.

The layout and the record are described in ``docs/shared-raw-data.md``. ``record.json`` is
written last, so its presence marks a month as published. Nothing is deleted from the volume.
"""

import hashlib
import io
import json
import logging
import os
import tempfile
from dataclasses import asdict, replace
from pathlib import Path
from typing import BinaryIO, Protocol

from databricks.sdk.errors import NotFound

from airline_research.ingestion.common.manifest import PeriodRecord, _sha256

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


class ChecksumError(ValueError):
    """A data file's SHA-256 differs from the one in its record."""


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


def _check(actual: str, record: PeriodRecord, subject: str) -> None:
    if actual != record.sha256:
        raise ChecksumError(f"{subject} has SHA-256 {actual}, but its record has {record.sha256}")


def _is_published(files: Files, record_path: str) -> bool:
    try:
        contents = _open_remote(files, record_path)
    except NotFound:
        return False
    contents.close()
    return True


def upload_data_file(
    files: Files,
    data: Path,
    record: PeriodRecord,
    folder: str,
    *,
    overwrite: bool = False,
) -> PeriodRecord:
    """Publish ``data`` and ``record`` in ``folder`` and return the record as published.

    The data is read back and checked before the record is written. A month that has a record
    raises ``FileExistsError`` unless ``overwrite`` is true. Data without a record, left by an
    interrupted upload, is replaced. A ``ChecksumError`` means that no record was written; after
    an ``overwrite``, the earlier record then no longer matches the data and downloads refuse it.
    """
    data_path = f"{folder}/{DATA_NAME}"
    record_path = f"{folder}/{RECORD_NAME}"
    published = replace(record, file=DATA_NAME)
    _check(_sha256(data), published, str(data))
    if not overwrite and _is_published(files, record_path):
        raise FileExistsError(f"{record_path} already exists; pass overwrite=True to replace it")
    with data.open("rb") as handle:
        files.upload(data_path, handle, overwrite=True)
    with _open_remote(files, data_path) as stream:
        _check(_copy_and_hash(stream), published, data_path)
    payload = json.dumps(asdict(published), indent=2, sort_keys=True) + "\n"
    files.upload(record_path, io.BytesIO(payload.encode()), overwrite=overwrite)
    logger.info("Uploaded %s to %s", published.period, folder)
    return published


def download_data_file(files: Files, folder: str, destination: Path) -> PeriodRecord:
    """Write ``data.parquet`` and ``record.json`` from ``folder`` into ``destination``.

    Local files are put in place only when the data matches the record's checksum; otherwise
    ``ChecksumError`` is raised. A month without a record raises ``NotFound``.
    """
    with _open_remote(files, f"{folder}/{RECORD_NAME}") as stream:
        payload = stream.read()
    record = PeriodRecord(**json.loads(payload))
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        data = Path(temporary) / DATA_NAME
        with _open_remote(files, f"{folder}/{DATA_NAME}") as stream, data.open("wb") as target:
            _check(_copy_and_hash(stream, target), record, f"{folder}/{DATA_NAME}")
        record_file = Path(temporary) / RECORD_NAME
        record_file.write_bytes(payload)
        os.replace(data, destination / DATA_NAME)
        os.replace(record_file, destination / RECORD_NAME)
    logger.info("Downloaded %s to %s", record.period, destination)
    return record
