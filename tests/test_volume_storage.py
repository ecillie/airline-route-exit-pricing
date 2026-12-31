import hashlib
import io
import json
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import BinaryIO

import pytest
from databricks.sdk.errors import NotFound
from databricks.sdk.service.files import DirectoryEntry

from airline_research import storage
from airline_research.ingestion.common.manifest import PeriodRecord
from airline_research.util.paths import VOLUME_ROOT, on_time_volume_dir, volume_dir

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

    def list_directory_contents(self, directory_path: str) -> Iterator[DirectoryEntry]:
        prefix = f"{directory_path}/"
        children = {
            path.removeprefix(prefix).partition("/")[0]: "/" in path.removeprefix(prefix)
            for path in self.stored
            if path.startswith(prefix)
        }
        if not children:
            raise NotFound(directory_path)
        for name, is_directory in children.items():
            yield DirectoryEntry(name=name, path=prefix + name, is_directory=is_directory)


class UnlistableFiles(FakeFiles):
    """A volume whose listings raise ``error``; with ``source``, only that source's folder does."""

    def __init__(self, error: Exception, source: str | None = None) -> None:
        super().__init__()
        self.error = error
        self.source = source

    def list_directory_contents(self, directory_path: str) -> Iterator[DirectoryEntry]:
        if self.source is None or directory_path.endswith(f"/{self.source}"):
            self.error.add_note(f"listed folder: {directory_path}")
            raise self.error
        return super().list_directory_contents(directory_path)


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


def test_published_periods_are_sorted_and_skip_folders_without_a_record(tmp_path: Path) -> None:
    files = FakeFiles()
    data, record = local_month(tmp_path)
    for period in ("2024", "2023"):
        storage.upload_data_file(
            files, data, replace(record, period=period), volume_dir("gdp", period)
        )
    files.stored[f"{volume_dir('gdp', '2022')}/data.parquet"] = CONTENT

    assert storage.published_periods(files, "gdp") == ["2023", "2024"]


def test_a_source_without_a_folder_has_no_published_periods() -> None:
    assert storage.published_periods(FakeFiles(), "gdp") == []


def test_published_on_time_months_are_listed_oldest_first(tmp_path: Path) -> None:
    files = FakeFiles()
    data, record = local_month(tmp_path)
    for period in ("2024-02", "2023-12", "2024-01"):
        storage.upload_data_file(
            files, data, replace(record, period=period), on_time_volume_dir(period)
        )

    assert storage.published_periods(files, "on_time") == ["2023-12", "2024-01", "2024-02"]


def test_an_on_time_month_without_a_record_is_not_listed(tmp_path: Path) -> None:
    files = FakeFiles()
    data, record = local_month(tmp_path)
    storage.upload_data_file(files, data, record, FOLDER)
    files.stored[f"{on_time_volume_dir('2024-09')}/data.parquet"] = CONTENT
    files.stored[f"{on_time_volume_dir('2025-01')}/data.parquet"] = CONTENT

    assert storage.published_periods(files, "on_time") == ["2024-08"]


class EmptyFolders(FakeFiles):
    """A volume whose folders exist but hold nothing."""

    def list_directory_contents(self, directory_path: str) -> Iterator[DirectoryEntry]:
        yield from ()


@pytest.mark.parametrize("files", [FakeFiles(), EmptyFolders()], ids=["missing", "empty"])
def test_an_on_time_folder_with_nothing_has_no_published_months(files: FakeFiles) -> None:
    assert storage.published_periods(files, "on_time") == []


def test_record_is_read_without_the_data(tmp_path: Path) -> None:
    files = FakeFiles()
    data, record = local_month(tmp_path)
    published = storage.upload_data_file(files, data, record, FOLDER)
    del files.stored[DATA_PATH]

    assert storage.read_record(files, FOLDER) == published


def test_reading_the_record_of_an_unpublished_period_raises_not_found() -> None:
    with pytest.raises(NotFound):
        storage.read_record(FakeFiles(), volume_dir("gdp", "2024"))


@pytest.mark.parametrize(
    "folder",
    [
        volume_dir("gdp", "2024-09"),
        on_time_volume_dir("2024-09"),
        volume_dir("on_time", "2024-08"),
        volume_dir("..", "2024-08"),
        f"{VOLUME_ROOT}/period=2024-08",
        f"{volume_dir('gdp', '2024-08')}/extra",
        "/Volumes/workspace/raw/other/gdp/period=2024-08",
    ],
)
def test_upload_refuses_a_folder_of_another_period_before_writing(
    tmp_path: Path, folder: str
) -> None:
    files = FakeFiles()
    data, record = local_month(tmp_path)

    with pytest.raises(ValueError, match="not a volume folder"):
        storage.upload_data_file(files, data, record, folder)

    assert files.stored == {}
