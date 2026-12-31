import hashlib
import json
import math
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import BinaryIO

import pandas as pd
import pytest
from databricks.sdk.errors import NotFound
from test_volume_storage import FakeFiles, Response

from airline_research.storage import ChecksumError
from airline_research.table_storage import (
    TableInput,
    read_table,
    read_table_record,
    save_table,
)
from airline_research.util.paths import (
    CLEANED_ROOT,
    DATASETS_ROOT,
    VOLUME_ROOT,
    cleaned_table_dir,
    dataset_table_dir,
)

NA = pd.NA
NAN = float("nan")
FOLDER = cleaned_table_dir("db1b", "2021Q1")
DATA_PATH = f"{FOLDER}/data.parquet"
RECORD_PATH = f"{FOLDER}/record.json"
INPUTS = [
    TableInput(folder=f"{VOLUME_ROOT}/db1b/period=2021Q1", sha256="ab" * 32),
    TableInput(folder=cleaned_table_dir("airports"), sha256="cd" * 32),
]


def table(rows: int = 3) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "flights": pd.Series([7, 5, 6], dtype="int64"),
            "quarter": pd.period_range("2021Q1", periods=3, freq="Q"),
            "distance": pd.Series([802.5, NA, NAN], dtype=object),
            "city": pd.Series([None, "Dallas", None], dtype=object),
        }
    ).head(rows)


def markers(column: pd.Series) -> list[str]:
    """Tell ``pd.NA``, NaN, None and the values apart."""
    return [
        "NaN" if isinstance(value, float) and math.isnan(value) else repr(value) for value in column
    ]


class LoggingFiles(FakeFiles):
    """A volume that lists the calls made to it."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, str]] = []

    def upload(self, file_path: str, contents: BinaryIO, *, overwrite: bool) -> None:
        self.calls.append(("upload", file_path))
        super().upload(file_path, contents, overwrite=overwrite)

    def download(self, file_path: str) -> Response:
        self.calls.append(("download", file_path))
        return super().download(file_path)


def test_cleaned_and_dataset_folders() -> None:
    assert CLEANED_ROOT == "/Volumes/workspace/airline_route_exit/cleaned"
    assert DATASETS_ROOT == "/Volumes/workspace/airline_route_exit/datasets"
    assert cleaned_table_dir("db1b") == f"{CLEANED_ROOT}/db1b"
    assert cleaned_table_dir("on_time", "2024-08") == f"{CLEANED_ROOT}/on_time/period=2024-08"
    assert dataset_table_dir("ulcc-thesis", "exits") == f"{DATASETS_ROOT}/ulcc-thesis/exits"


@pytest.mark.parametrize("name", ["", ".", "..", "a/b", "a b", "a=b", "a\n"])
def test_folder_names_outside_the_allowed_characters_are_refused(name: str) -> None:
    for build in (
        lambda: cleaned_table_dir(name),
        lambda: cleaned_table_dir(name, "2024"),
        lambda: cleaned_table_dir("gdp", name),
        lambda: dataset_table_dir(name, "exits"),
        lambda: dataset_table_dir("ulcc", name),
    ):
        with pytest.raises(ValueError):
            build()


@pytest.mark.parametrize(
    "folder",
    [cleaned_table_dir("airports"), FOLDER, dataset_table_dir("ulcc", "exits")],
    ids=["cleaned", "period", "dataset"],
)
def test_saved_table_reads_back_equal_with_its_missing_values(folder: str) -> None:
    files = FakeFiles()

    save_table(files, table(), folder, inputs=INPUTS)
    actual = read_table(files, folder)

    pd.testing.assert_frame_equal(actual, table(), check_exact=True)
    for name in ("distance", "city"):
        assert markers(actual[name]) == markers(table()[name])
    assert sorted(files.stored) == [f"{folder}/data.parquet", f"{folder}/record.json"]


def test_record_holds_checksum_rows_inputs_and_save_time() -> None:
    files = FakeFiles()

    record = save_table(files, table(), FOLDER, inputs=INPUTS)

    assert record.file == "data.parquet"
    assert record.rows == 3
    assert record.sha256 == hashlib.sha256(files.stored[DATA_PATH]).hexdigest()
    assert record.inputs == tuple(INPUTS)
    saved_at = datetime.fromisoformat(record.saved_at)
    assert saved_at.utcoffset() == timedelta(0)
    assert saved_at.isoformat(timespec="seconds") == record.saved_at
    stored = json.loads(files.stored[RECORD_PATH])
    assert stored["sha256"] == record.sha256
    assert stored["inputs"][0] == {"folder": INPUTS[0].folder, "sha256": INPUTS[0].sha256}
    assert read_table_record(files, FOLDER) == record


def test_record_is_written_after_the_data_is_read_back() -> None:
    files = LoggingFiles()

    save_table(files, table(), FOLDER, inputs=[])

    assert files.calls == [
        ("upload", DATA_PATH),
        ("download", DATA_PATH),
        ("upload", RECORD_PATH),
    ]


def test_save_damaged_on_the_way_writes_no_record() -> None:
    files = FakeFiles(damaged=(DATA_PATH,))

    with pytest.raises(ChecksumError):
        save_table(files, table(), FOLDER, inputs=INPUTS)

    assert RECORD_PATH not in files.stored
    with pytest.raises(NotFound):
        read_table(files, FOLDER)


def test_damaged_save_over_an_older_table_makes_reads_fail_until_saved_again() -> None:
    files = FakeFiles()
    save_table(files, table(), FOLDER, inputs=INPUTS)
    older_record = files.stored[RECORD_PATH]
    files.damaged = (DATA_PATH,)

    with pytest.raises(ChecksumError):
        save_table(files, table(2), FOLDER, inputs=INPUTS)

    assert files.stored[RECORD_PATH] == older_record
    with pytest.raises(ChecksumError):
        read_table(files, FOLDER)

    files.damaged = ()
    save_table(files, table(2), FOLDER, inputs=INPUTS)

    assert len(read_table(files, FOLDER)) == 2


def test_reading_data_changed_after_the_save_raises_checksum_error() -> None:
    files = FakeFiles()
    save_table(files, table(), FOLDER, inputs=INPUTS)
    files.stored[DATA_PATH] = b"changed"

    with pytest.raises(ChecksumError):
        read_table(files, FOLDER)


def test_table_never_saved_raises_not_found() -> None:
    with pytest.raises(NotFound):
        read_table(FakeFiles(), FOLDER)
    with pytest.raises(NotFound):
        read_table_record(FakeFiles(), FOLDER)


@pytest.mark.parametrize(
    "folder",
    [
        f"{VOLUME_ROOT}/db1b/period=2021Q1",
        CLEANED_ROOT,
        f"{CLEANED_ROOT}/db1b/2021Q1",
        f"{CLEANED_ROOT}/db1b/period=2021Q1/extra",
        f"{CLEANED_ROOT}/..",
        f"{CLEANED_ROOT}/db1b/",
        f"{DATASETS_ROOT}/ulcc",
        f"{DATASETS_ROOT}/ulcc/..",
        "/Volumes/workspace/airline_route_exit/other/db1b",
    ],
)
def test_save_outside_the_table_folders_uploads_nothing(folder: str) -> None:
    files = FakeFiles()

    with pytest.raises(ValueError):
        save_table(files, table(), folder, inputs=INPUTS)

    assert files.stored == {}


def test_table_parquet_cannot_hold_unchanged_uploads_nothing() -> None:
    files = FakeFiles()
    mixed = pd.DataFrame({"value": pd.Series([1, "one"], dtype=object)})

    with pytest.raises(ValueError, match="cleaned/db1b/period=2021Q1"):
        save_table(files, mixed, FOLDER, inputs=INPUTS)

    assert files.stored == {}


def test_save_and_read_leave_no_local_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    files = FakeFiles()
    save_table(files, table(), FOLDER, inputs=INPUTS)

    read_table(files, FOLDER)

    assert list(tmp_path.iterdir()) == []
