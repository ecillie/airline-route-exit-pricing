import pytest
from test_volume_storage import FakeFiles

from airline_research.ingestion import custom
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.run_all import IngestError, run_all
from airline_research.util.paths import volume_dir

PERIOD = "airport_cbd_distances"
CSV_NAME = f"{PERIOD}.csv"


class CountingFiles(FakeFiles):
    """A volume that also lists the paths uploaded since ``uploaded`` was last cleared."""

    def __init__(self):
        super().__init__()
        self.uploaded: list[str] = []

    def upload(self, file_path, contents, *, overwrite):
        super().upload(file_path, contents, overwrite=overwrite)
        self.uploaded.append(file_path)


def write_csv(root, distance="21.3"):
    folder = root / "custom"
    folder.mkdir(parents=True, exist_ok=True)
    header = ",".join(custom.CBD_SCHEMA.names)
    row = f"AA,American,2021,DFW,1.0,10.0,{distance},note,Dallas,driving,https://example.org"
    (folder / CSV_NAME).write_text(f"{header}\n{row}\n")


def publish_then_empty(tmp_path):
    """A volume holding the CBD Parquet, and a raw folder with neither it nor its CSV."""
    files = CountingFiles()
    write_csv(tmp_path / "first")
    run_all("custom", raw_folder=tmp_path / "first", volume=files)
    files.uploaded.clear()
    return files, tmp_path / "raw"


def parquet_of(root):
    return (root / "custom" / f"{PERIOD}.parquet").read_bytes()


def published_parquet(files):
    return files.stored[f"{volume_dir('custom', PERIOD)}/data.parquet"]


def test_without_a_csv_the_parquet_is_restored_and_not_converted(tmp_path):
    files, root = publish_then_empty(tmp_path)

    for _ in range(2):
        assert run_all("custom", raw_folder=root, volume=files) == {"custom": []}

    assert parquet_of(root) == published_parquet(files)
    assert PERIOD in read_manifest(root / "custom")
    assert files.uploaded == []


def test_without_a_csv_a_local_parquet_is_kept_when_there_is_no_volume(tmp_path):
    write_csv(tmp_path)
    run_all("custom", raw_folder=tmp_path)
    (tmp_path / "custom" / CSV_NAME).unlink()
    before = parquet_of(tmp_path)

    assert run_all("custom", raw_folder=tmp_path) == {"custom": []}
    assert parquet_of(tmp_path) == before


def test_without_a_csv_a_local_parquet_that_differs_is_a_mismatch(tmp_path):
    files, root = publish_then_empty(tmp_path)
    write_csv(root, distance="30.0")
    run_all("custom", raw_folder=root)
    (root / "custom" / CSV_NAME).unlink()
    before = parquet_of(root)

    with pytest.raises(IngestError, match="VolumeMismatchError"):
        run_all("custom", raw_folder=root, volume=files)

    assert parquet_of(root) == before
    assert files.uploaded == []


@pytest.mark.parametrize("with_volume", [False, True])
def test_without_a_csv_or_parquet_the_missing_csv_is_reported(tmp_path, with_volume):
    volume = CountingFiles() if with_volume else None

    with pytest.raises(IngestError) as raised:
        run_all("custom", raw_folder=tmp_path, volume=volume)

    assert isinstance(raised.value.failures["custom"], FileNotFoundError)
    assert str(tmp_path / "custom" / CSV_NAME) in str(raised.value)


def test_an_edited_csv_replaces_the_volume_copy_without_force(tmp_path):
    files, root = publish_then_empty(tmp_path)
    old = published_parquet(files)
    write_csv(root, distance="30.0")

    run_all("custom", raw_folder=root, volume=files)

    assert published_parquet(files) != old
    assert published_parquet(files) == parquet_of(root)


@pytest.mark.parametrize("force", [False, True])
def test_an_unchanged_csv_overwrites_nothing(tmp_path, force):
    files, root = publish_then_empty(tmp_path)
    write_csv(root)

    run_all("custom", raw_folder=root, volume=files, force=force)

    assert files.uploaded == []


def test_a_rejected_csv_leaves_the_volume_copy(tmp_path):
    files, root = publish_then_empty(tmp_path)
    write_csv(root, distance="far")

    with pytest.raises(IngestError, match="distance_to_cbd_miles"):
        run_all("custom", raw_folder=root, volume=files)

    assert files.uploaded == []


def test_the_csv_is_never_uploaded(tmp_path):
    files = CountingFiles()
    write_csv(tmp_path)
    run_all("custom", raw_folder=tmp_path, volume=files)
    write_csv(tmp_path, distance="30.0")
    run_all("custom", raw_folder=tmp_path, volume=files)

    folder = volume_dir("custom", PERIOD)
    assert set(files.stored) == {f"{folder}/data.parquet", f"{folder}/record.json"}
    assert (tmp_path / "custom" / CSV_NAME).read_bytes() not in files.stored.values()
