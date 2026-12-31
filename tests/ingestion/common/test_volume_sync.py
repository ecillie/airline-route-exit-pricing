import hashlib
import tempfile
from pathlib import Path

import pytest
from databricks.sdk.errors import NotFound
from test_volume_storage import FakeFiles, UnlistableFiles

from airline_research import storage
from airline_research.ingestion.common import volume_sync
from airline_research.ingestion.common.manifest import PeriodRecord, read_manifest, record_period
from airline_research.util.paths import on_time_volume_dir, volume_dir


def add_local(folder: Path, period: str, content: bytes) -> PeriodRecord:
    folder.parent.mkdir(parents=True, exist_ok=True)
    staged = folder.parent / "staged.parquet"
    staged.write_bytes(content)
    return record_period(
        folder,
        period,
        staged,
        rows=3,
        url=f"https://example.test/{period}.zip",
        downloaded_at="2024-11-02T14:03:05+00:00",
        source_sha256="ab" * 32,
    )


def add_remote(files: FakeFiles, tmp_path: Path, period: str, content: bytes) -> None:
    folder = tmp_path / "other_machine" / "gdp"
    record = add_local(folder, period, content)
    storage.upload_data_file(files, folder / record.file, record, volume_dir("gdp", period))


def contents(folder: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def test_a_period_only_in_the_volume_is_restored_and_recorded(tmp_path: Path) -> None:
    files = FakeFiles()
    for period in ("2024", "2023"):
        add_remote(files, tmp_path, period, period.encode())
    folder = tmp_path / "gdp"

    restored = volume_sync.restore(files, "gdp", folder, periods=["2024", "2023"])

    assert restored == ["2023", "2024"]
    assert read_manifest(folder) == read_manifest(tmp_path / "other_machine" / "gdp")
    assert sorted(contents(folder)) == ["2023.parquet", "2024.parquet", "manifest.json"]
    assert (folder / "2024.parquet").read_bytes() == b"2024"


def test_a_named_period_already_in_the_folder_is_replaced(tmp_path: Path) -> None:
    files = FakeFiles()
    add_remote(files, tmp_path, "2024", b"volume")
    folder = tmp_path / "gdp"
    add_local(folder, "2024", b"local")

    assert volume_sync.restore(files, "gdp", folder, periods=["2024"]) == ["2024"]

    assert read_manifest(folder)["2024"].sha256 == hashlib.sha256(b"volume").hexdigest()
    assert (folder / "2024.parquet").read_bytes() == b"volume"


def test_named_periods_are_restored_without_listing_and_others_are_left_alone(
    tmp_path: Path,
) -> None:
    files = UnlistableFiles(AssertionError("the volume was listed"))
    for period in ("2021", "2022", "2023", "2024"):
        add_remote(files, tmp_path, period, b"volume")
    folder = tmp_path / "gdp"
    add_local(folder, "2022", b"not named")
    add_local(folder, "2020", b"only on disk")
    before = contents(folder)

    restored = volume_sync.restore(files, "gdp", folder, periods=["2024", "2023"])

    assert restored == ["2023", "2024"]
    assert sorted(read_manifest(folder)) == ["2020", "2022", "2023", "2024"]
    assert "2021.parquet" not in contents(folder)
    for name in ("2020.parquet", "2022.parquet"):
        assert contents(folder)[name] == before[name]


def test_a_named_period_that_is_not_published_raises(tmp_path: Path) -> None:
    files = UnlistableFiles(AssertionError("the volume was listed"))

    with pytest.raises(NotFound):
        volume_sync.restore(files, "gdp", tmp_path / "gdp", periods=["2024"])


def test_on_time_months_move_through_their_year_and_month_folders(tmp_path: Path) -> None:
    files = FakeFiles()
    published: list[PeriodRecord] = []

    def download(folder: Path) -> None:
        published.append(add_local(folder, "2024-08", b"data"))

    volume_sync.publish_period(files, "on_time", "2024-08", download)
    second = tmp_path / "second" / "on_time"
    restored = volume_sync.restore(files, "on_time", second, periods=["2024-08"])

    assert restored == ["2024-08"]
    assert f"{on_time_volume_dir('2024-08')}/data.parquet" in files.stored
    assert read_manifest(second) == {"2024-08": published[0]}


@pytest.mark.parametrize(
    ("source", "period", "volume_folder"),
    [
        ("gdp", "2024", volume_dir("gdp", "2024")),
        ("on_time", "2024-08", on_time_volume_dir("2024-08")),
    ],
)
def test_one_period_is_published_from_a_folder_that_is_then_removed(
    tmp_path: Path, monkeypatch, source: str, period: str, volume_folder: str
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    files = FakeFiles()
    used: list[Path] = []

    def download(folder: Path) -> None:
        used.append(folder)
        add_local(folder, period, b"data")

    volume_sync.publish_period(files, source, period, download)

    assert storage.read_record(files, volume_folder).period == period
    assert files.stored[f"{volume_folder}/data.parquet"] == b"data"
    assert not used[0].exists()


@pytest.mark.parametrize("failing_step", ["download", "upload"])
def test_the_folder_is_removed_when_a_step_fails(
    tmp_path: Path, monkeypatch, failing_step: str
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    files = FakeFiles(damaged=(f"{volume_dir('gdp', '2024')}/data.parquet",))
    used: list[Path] = []

    def download(folder: Path) -> None:
        used.append(folder)
        add_local(folder, "2024", b"data")
        if failing_step == "download":
            raise ConnectionError("dropped")

    expected = ConnectionError if failing_step == "download" else storage.ChecksumError
    with pytest.raises(expected):
        volume_sync.publish_period(files, "gdp", "2024", download)

    assert not used[0].exists()
