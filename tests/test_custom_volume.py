import pytest
from test_volume_storage import FakeFiles

from airline_research import storage
from airline_research.ingestion import custom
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


def files_in(root):
    return sorted(path.name for path in (root / "custom").glob("*"))


def publish_then_empty(tmp_path):
    """A volume holding the CBD Parquet, and a raw folder with neither it nor its CSV."""
    files = CountingFiles()
    write_csv(tmp_path / "first")
    run_all("custom", raw_folder=tmp_path / "first", volume=files)
    files.uploaded.clear()
    return files, tmp_path / "raw"


def parquet_of(root):
    return (root / "custom" / f"{PERIOD}.parquet").read_bytes()


def converted_without_a_volume(tmp_path, distance):
    write_csv(tmp_path / "reference", distance=distance)
    run_all("custom", raw_folder=tmp_path / "reference")
    return parquet_of(tmp_path / "reference")


def published_parquet(files):
    return files.stored[f"{volume_dir('custom', PERIOD)}/data.parquet"]


def published_url(files):
    return storage.read_record(files, volume_dir("custom", PERIOD)).url


def test_a_first_run_leaves_only_the_unchanged_csv_and_records_its_name(tmp_path):
    files = CountingFiles()
    write_csv(tmp_path)
    csv = tmp_path / "custom" / CSV_NAME
    before = csv.read_bytes()

    fetched = run_all("custom", raw_folder=tmp_path, volume=files)

    assert fetched == {"custom": [PERIOD]}
    assert files_in(tmp_path) == [CSV_NAME]
    assert csv.read_bytes() == before
    assert published_url(files) == CSV_NAME


def test_without_a_csv_the_volume_copy_is_reused_and_nothing_is_written(tmp_path):
    files, root = publish_then_empty(tmp_path)

    for _ in range(2):
        assert run_all("custom", raw_folder=root, volume=files) == {"custom": []}

    assert files_in(root) == []
    assert files.uploaded == []


def test_without_a_csv_a_local_parquet_is_kept_when_there_is_no_volume(tmp_path):
    write_csv(tmp_path)
    run_all("custom", raw_folder=tmp_path)
    (tmp_path / "custom" / CSV_NAME).unlink()
    before = parquet_of(tmp_path)

    assert run_all("custom", raw_folder=tmp_path) == {"custom": []}
    assert parquet_of(tmp_path) == before


def test_without_a_csv_a_local_parquet_that_differs_is_ignored(tmp_path):
    files, root = publish_then_empty(tmp_path)
    write_csv(root, distance="30.0")
    run_all("custom", raw_folder=root)
    (root / "custom" / CSV_NAME).unlink()
    before = parquet_of(root)

    assert run_all("custom", raw_folder=root, volume=files) == {"custom": []}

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
    write_csv(root, distance="30.0")

    fetched = run_all("custom", raw_folder=root, volume=files)

    assert fetched == {"custom": [PERIOD]}
    assert published_parquet(files) == converted_without_a_volume(tmp_path, "30.0")
    assert published_url(files) == CSV_NAME
    assert files_in(root) == [CSV_NAME]


@pytest.mark.parametrize("force", [False, True])
def test_an_unchanged_csv_uploads_nothing_and_is_reused(tmp_path, force):
    files, root = publish_then_empty(tmp_path)
    write_csv(root)

    fetched = run_all("custom", raw_folder=root, volume=files, force=force)

    assert fetched == {"custom": []}
    assert files.uploaded == []
    assert files_in(root) == [CSV_NAME]


def test_a_rejected_csv_is_named_and_leaves_the_volume_copy(tmp_path):
    files, root = publish_then_empty(tmp_path)
    write_csv(root, distance="far")

    with pytest.raises(IngestError, match="distance_to_cbd_miles") as raised:
        run_all("custom", raw_folder=root, volume=files)

    assert str(root / "custom" / CSV_NAME) in str(raised.value)
    assert files.uploaded == []
    assert files_in(root) == [CSV_NAME]


def test_the_csv_is_never_uploaded(tmp_path):
    files = CountingFiles()
    write_csv(tmp_path)
    run_all("custom", raw_folder=tmp_path, volume=files)
    write_csv(tmp_path, distance="30.0")
    run_all("custom", raw_folder=tmp_path, volume=files)

    folder = volume_dir("custom", PERIOD)
    assert set(files.stored) == {f"{folder}/data.parquet", f"{folder}/record.json"}
    assert (tmp_path / "custom" / CSV_NAME).read_bytes() not in files.stored.values()
