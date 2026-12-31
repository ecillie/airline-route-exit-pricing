import hashlib
from dataclasses import replace
from pathlib import Path

import pytest
from databricks.sdk.errors import PermissionDenied
from test_table_storage import LoggingFiles, table
from test_volume_storage import FakeFiles, Response, UnlistableFiles, local_month

from airline_research import storage
from airline_research.table_storage import (
    TableInput,
    TableRecord,
    changed_inputs,
    save_table,
    saved_periods,
)
from airline_research.util.paths import cleaned_table_dir, volume_dir

RAW = volume_dir("db1b", "2021Q1")
AIRPORTS = cleaned_table_dir("airports")
OUTPUT = cleaned_table_dir("db1b", "2021Q1")


def publish_raw(files: FakeFiles, tmp_path: Path, content: bytes) -> TableInput:
    data, record = local_month(tmp_path, content)
    record = replace(record, period="2021Q1")
    storage.upload_data_file(files, data, record, RAW, overwrite=True)
    return TableInput(folder=RAW, sha256=hashlib.sha256(content).hexdigest())


def save_airports(files: FakeFiles, rows: int) -> TableInput:
    record = save_table(files, table(rows), AIRPORTS, inputs=[])
    return TableInput(folder=AIRPORTS, sha256=record.sha256)


def build(files: FakeFiles, tmp_path: Path) -> TableRecord:
    """Save a table built from the airports table and one raw period, in that order."""
    inputs = [save_airports(files, 3), publish_raw(files, tmp_path, b"first")]
    return save_table(files, table(), OUTPUT, inputs=inputs)


def test_unchanged_inputs_are_not_reported(tmp_path: Path) -> None:
    files = FakeFiles()
    record = build(files, tmp_path)

    assert changed_inputs(files, record) == []


@pytest.mark.parametrize("changed", [0, 1], ids=["saved table", "raw period"])
def test_input_saved_again_with_other_data_is_reported(tmp_path: Path, changed: int) -> None:
    files = FakeFiles()
    record = build(files, tmp_path)

    if changed == 0:
        save_airports(files, 2)
    else:
        publish_raw(files, tmp_path, b"second")

    assert changed_inputs(files, record) == [record.inputs[changed]]


@pytest.mark.parametrize("removed", [0, 1], ids=["saved table", "raw period"])
def test_input_without_a_record_is_reported(tmp_path: Path, removed: int) -> None:
    files = FakeFiles()
    record = build(files, tmp_path)

    del files.stored[f"{record.inputs[removed].folder}/record.json"]

    assert changed_inputs(files, record) == [record.inputs[removed]]


def test_changed_inputs_keep_their_recorded_order(tmp_path: Path) -> None:
    files = FakeFiles()
    record = build(files, tmp_path)

    publish_raw(files, tmp_path, b"second")
    save_airports(files, 2)

    assert changed_inputs(files, record) == list(record.inputs)


def test_checking_inputs_downloads_only_their_records(tmp_path: Path) -> None:
    files = LoggingFiles()
    record = build(files, tmp_path)
    files.calls.clear()

    changed_inputs(files, record)

    assert files.calls == [
        ("download", f"{AIRPORTS}/record.json"),
        ("download", f"{RAW}/record.json"),
    ]


class DeniedFiles(FakeFiles):
    def download(self, file_path: str) -> Response:
        raise PermissionDenied(file_path)


def test_a_refused_read_is_an_error_and_not_a_changed_input(tmp_path: Path) -> None:
    record = build(FakeFiles(), tmp_path)

    with pytest.raises(PermissionDenied):
        changed_inputs(DeniedFiles(), record)


def test_saved_periods_are_the_periods_with_a_record_sorted() -> None:
    files = LoggingFiles()
    for period in ("2021Q3", "2020Q4", "2021Q1"):
        save_table(files, table(), cleaned_table_dir("db1b", period), inputs=[])
    files.stored[f"{cleaned_table_dir('db1b', '2021Q2')}/data.parquet"] = b"no record"
    files.calls.clear()

    assert saved_periods(files, "db1b") == ["2020Q4", "2021Q1", "2021Q3"]
    assert all(path.endswith("/record.json") for _, path in files.calls)


@pytest.mark.parametrize("save_unpartitioned", [False, True], ids=["nothing", "no periods"])
def test_table_without_saved_periods_lists_none(save_unpartitioned: bool) -> None:
    files = FakeFiles()
    if save_unpartitioned:
        save_airports(files, 3)

    assert saved_periods(files, "airports") == []


def test_a_failed_listing_is_an_error_and_not_an_empty_list() -> None:
    with pytest.raises(PermissionDenied):
        saved_periods(UnlistableFiles(PermissionDenied("denied")), "db1b")
