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


def remote_data(files: FakeFiles, period: str) -> bytes:
    return files.stored[f"{volume_dir('gdp', period)}/data.parquet"]


def test_a_period_only_in_the_volume_is_restored_and_recorded(tmp_path: Path) -> None:
    files = FakeFiles()
    for period in ("2024", "2023"):
        add_remote(files, tmp_path, period, period.encode())
    folder = tmp_path / "gdp"

    assert volume_sync.restore(files, "gdp", folder) == ["2023", "2024"]

    assert read_manifest(folder) == read_manifest(tmp_path / "other_machine" / "gdp")
    assert sorted(contents(folder)) == ["2023.parquet", "2024.parquet", "manifest.json"]
    assert (folder / "2024.parquet").read_bytes() == b"2024"


@pytest.mark.parametrize("lost", ["2024.parquet", "manifest.json"])
def test_a_missing_file_or_manifest_entry_is_restored(tmp_path: Path, lost: str) -> None:
    files = FakeFiles()
    add_remote(files, tmp_path, "2024", b"data")
    folder = tmp_path / "gdp"
    volume_sync.restore(files, "gdp", folder)
    (folder / lost).unlink()

    assert volume_sync.restore(files, "gdp", folder) == ["2024"]

    assert read_manifest(folder)["2024"].sha256 == hashlib.sha256(b"data").hexdigest()
    assert (folder / "2024.parquet").read_bytes() == b"data"


def test_a_skipped_period_is_neither_compared_nor_restored(tmp_path: Path) -> None:
    files = FakeFiles()
    add_remote(files, tmp_path, "2023", b"volume")
    add_remote(files, tmp_path, "2024", b"volume")
    folder = tmp_path / "gdp"
    add_local(folder, "2024", b"local")
    before = contents(folder)

    assert volume_sync.restore(files, "gdp", folder, skip=("2023", "2024")) == []

    assert contents(folder) == before


def test_a_skipped_period_is_not_restored_even_when_named(tmp_path: Path) -> None:
    files = FakeFiles()
    add_remote(files, tmp_path, "2023", b"volume")
    add_remote(files, tmp_path, "2024", b"volume")
    folder = tmp_path / "gdp"

    restored = volume_sync.restore(files, "gdp", folder, periods=["2023", "2024"], skip=("2024",))

    assert restored == ["2023"]
    assert sorted(contents(folder)) == ["2023.parquet", "manifest.json"]


def test_named_periods_are_restored_without_listing_and_others_are_left_alone(
    tmp_path: Path,
) -> None:
    files = UnlistableFiles(AssertionError("the volume was listed"))
    for period in ("2021", "2022", "2023", "2024"):
        add_remote(files, tmp_path, period, b"volume")
    folder = tmp_path / "gdp"
    add_local(folder, "2022", b"local, differs")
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


def test_a_period_only_on_disk_is_uploaded_once(tmp_path: Path) -> None:
    files = FakeFiles()
    folder = tmp_path / "gdp"
    record = add_local(folder, "2024", b"data")

    assert volume_sync.publish(files, "gdp", folder) == ["2024"]
    assert volume_sync.publish(files, "gdp", folder) == []

    published = storage.read_record(files, volume_dir("gdp", "2024"))
    assert (published.sha256, published.source_sha256) == (record.sha256, "ab" * 32)
    assert remote_data(files, "2024") == b"data"


def test_a_manifest_entry_without_its_file_is_not_uploaded(tmp_path: Path) -> None:
    files = FakeFiles()
    folder = tmp_path / "gdp"
    add_local(folder, "2024", b"data")
    (folder / "2024.parquet").unlink()

    assert volume_sync.publish(files, "gdp", folder) == []
    assert files.stored == {}


@pytest.mark.parametrize("step", [volume_sync.restore, volume_sync.publish])
@pytest.mark.parametrize("edited_after_recording", [False, True])
def test_a_differing_period_fails_and_neither_copy_changes(
    tmp_path: Path, step, edited_after_recording: bool
) -> None:
    files = FakeFiles()
    add_remote(files, tmp_path, "2024", b"volume")
    add_remote(files, tmp_path, "2022", b"only in the volume")
    folder = tmp_path / "gdp"
    add_local(folder, "2023", b"only on disk")
    add_local(folder, "2024", b"volume" if edited_after_recording else b"local")
    (folder / "2024.parquet").write_bytes(b"local")
    disk, volume = contents(folder), dict(files.stored)

    with pytest.raises(volume_sync.VolumeMismatchError) as error:
        step(files, "gdp", folder)

    message = str(error.value)
    assert "gdp 2024" in message
    assert hashlib.sha256(b"local").hexdigest() in message
    assert hashlib.sha256(b"volume").hexdigest() in message
    assert "--force replaces the volume copy" in message
    assert contents(folder) == disk
    assert files.stored == volume


def test_a_differing_file_without_a_manifest_entry_fails(tmp_path: Path) -> None:
    files = FakeFiles()
    add_remote(files, tmp_path, "2024", b"volume")
    folder = tmp_path / "gdp"
    folder.mkdir()
    (folder / "2024.parquet").write_bytes(b"local")

    with pytest.raises(volume_sync.VolumeMismatchError):
        volume_sync.restore(files, "gdp", folder)

    assert contents(folder) == {"2024.parquet": b"local"}


def test_a_custom_mismatch_asks_for_the_csv_instead_of_force(tmp_path: Path) -> None:
    files = FakeFiles()
    period = "airport_cbd_distances"
    other = tmp_path / "other_machine" / "custom"
    record = add_local(other, period, b"volume")
    storage.upload_data_file(files, other / record.file, record, volume_dir("custom", period))
    folder = tmp_path / "custom"
    add_local(folder, period, b"local")

    with pytest.raises(volume_sync.VolumeMismatchError) as error:
        volume_sync.restore(files, "custom", folder)

    message = str(error.value)
    assert "restore the CBD CSV and run ingest again" in message
    assert "--force" not in message


def test_a_forced_period_replaces_the_volume_copy(tmp_path: Path) -> None:
    files = FakeFiles()
    add_remote(files, tmp_path, "2024", b"volume")
    folder = tmp_path / "gdp"
    record = add_local(folder, "2024", b"local")

    assert volume_sync.publish(files, "gdp", folder, forced=("2024",)) == ["2024"]

    assert remote_data(files, "2024") == b"local"
    assert storage.read_record(files, volume_dir("gdp", "2024")).sha256 == record.sha256


def test_on_time_months_move_through_their_year_and_month_folders(tmp_path: Path) -> None:
    files = FakeFiles()
    first = tmp_path / "first" / "on_time"
    add_local(first, "2024-08", b"data")

    assert volume_sync.publish(files, "on_time", first) == ["2024-08"]
    assert volume_sync.publish(files, "on_time", first) == []
    second = tmp_path / "second" / "on_time"
    assert volume_sync.restore(files, "on_time", second) == ["2024-08"]

    assert f"{on_time_volume_dir('2024-08')}/data.parquet" in files.stored
    assert read_manifest(second) == read_manifest(first)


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
