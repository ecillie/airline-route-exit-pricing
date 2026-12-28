import hashlib
import io
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import BinaryIO

import pytest
from databricks.sdk.errors import NotFound

from airline_research import storage
from airline_research.ingestion.common.manifest import PeriodRecord
from airline_research.util.paths import on_time_volume_dir

FOLDER = "/Volumes/workspace/raw/bts/on_time/year=2024/month=08"
DATA_PATH = f"{FOLDER}/data.parquet"
RECORD_PATH = f"{FOLDER}/record.json"
CONTENT = b"parquet bytes" * 200_000


@dataclass
class Response:
    contents: BinaryIO


class FakeFiles:
    """An in-memory volume. ``damaged`` paths are stored with their last byte changed."""

    def __init__(self, damaged: tuple[str, ...] = ()) -> None:
        self.stored: dict[str, bytes] = {}
        self.damaged = damaged

    def upload(self, file_path: str, contents: BinaryIO, *, overwrite: bool) -> None:
        if file_path in self.stored and not overwrite:
            raise AssertionError(f"{file_path} exists")
        payload = contents.read()
        if file_path in self.damaged:
            payload = payload[:-1] + b"!"
        self.stored[file_path] = payload

    def download(self, file_path: str) -> Response:
        if file_path not in self.stored:
            raise NotFound(file_path)
        return Response(io.BytesIO(self.stored[file_path]))


def local_month(tmp_path: Path, content: bytes = CONTENT) -> tuple[Path, PeriodRecord]:
    data = tmp_path / "2024-08.parquet"
    data.write_bytes(content)
    record = PeriodRecord(
        period="2024-08",
        file=data.name,
        rows=3,
        sha256=hashlib.sha256(content).hexdigest(),
        url="https://example.test/2024_8.zip",
        downloaded_at="2024-11-02T14:03:05+00:00",
        source_sha256="ab" * 32,
    )
    return data, record


def test_uploaded_month_downloads_with_the_same_checksum(tmp_path: Path) -> None:
    files = FakeFiles()
    data, record = local_month(tmp_path)

    published = storage.upload_data_file(files, data, record, FOLDER)
    destination = tmp_path / "out"
    downloaded = storage.download_data_file(files, FOLDER, destination)

    assert downloaded == published
    assert downloaded.file == "data.parquet"
    assert hashlib.sha256((destination / "data.parquet").read_bytes()).hexdigest() == record.sha256
    assert json.loads((destination / "record.json").read_text()) == asdict(published)
    assert sorted(path.name for path in destination.iterdir()) == ["data.parquet", "record.json"]
    assert sorted(files.stored) == [DATA_PATH, RECORD_PATH]


def test_upload_refuses_a_local_file_that_differs_from_its_record(tmp_path: Path) -> None:
    files = FakeFiles()
    data, record = local_month(tmp_path)
    data.write_bytes(b"changed")

    with pytest.raises(storage.ChecksumError):
        storage.upload_data_file(files, data, record, FOLDER)

    assert files.stored == {}


def test_upload_writes_no_record_when_the_read_back_differs(tmp_path: Path) -> None:
    files = FakeFiles(damaged=(DATA_PATH,))
    data, record = local_month(tmp_path)

    with pytest.raises(storage.ChecksumError):
        storage.upload_data_file(files, data, record, FOLDER)

    assert RECORD_PATH not in files.stored


def test_download_of_damaged_data_leaves_no_local_file(tmp_path: Path) -> None:
    files = FakeFiles()
    data, record = local_month(tmp_path)
    storage.upload_data_file(files, data, record, FOLDER)
    files.stored[DATA_PATH] = b"damaged"
    destination = tmp_path / "out"

    with pytest.raises(storage.ChecksumError):
        storage.download_data_file(files, FOLDER, destination)

    assert list(destination.iterdir()) == []


def test_download_of_an_unpublished_month_raises_not_found(tmp_path: Path) -> None:
    files = FakeFiles()
    files.stored[DATA_PATH] = CONTENT

    with pytest.raises(NotFound):
        storage.download_data_file(files, FOLDER, tmp_path / "out")


def test_published_month_is_replaced_only_when_asked(tmp_path: Path) -> None:
    files = FakeFiles()
    data, record = local_month(tmp_path)
    storage.upload_data_file(files, data, record, FOLDER)
    before = dict(files.stored)
    newer_data, newer_record = local_month(tmp_path, b"newer")

    with pytest.raises(FileExistsError):
        storage.upload_data_file(files, newer_data, newer_record, FOLDER)
    assert files.stored == before

    storage.upload_data_file(files, newer_data, newer_record, FOLDER, overwrite=True)

    assert files.stored[DATA_PATH] == b"newer"
    assert json.loads(files.stored[RECORD_PATH])["sha256"] == newer_record.sha256


def test_data_left_by_an_interrupted_upload_is_replaced(tmp_path: Path) -> None:
    files = FakeFiles()
    files.stored[DATA_PATH] = b"partial"
    data, record = local_month(tmp_path)

    storage.upload_data_file(files, data, record, FOLDER)

    assert files.stored[DATA_PATH] == CONTENT


def test_volume_folder_of_a_month() -> None:
    assert on_time_volume_dir("2024-08") == FOLDER


@pytest.mark.parametrize("period", ["2024-8", "2024-13", "202408", "2024-08/.."])
def test_volume_folder_refuses_other_text(period: str) -> None:
    with pytest.raises(ValueError):
        on_time_volume_dir(period)
