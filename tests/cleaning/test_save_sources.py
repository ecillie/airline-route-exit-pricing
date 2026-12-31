import hashlib
import tempfile
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pytest
from databricks.sdk.errors import PermissionDenied
from test_source_tables import ROWS, SCHEMAS, write
from test_volume_storage import FakeFiles, Response, UnlistableFiles

from airline_research import storage, table_storage
from airline_research.cleaning.save_sources import SaveError, save_source
from airline_research.cleaning.source_tables import FaultyPeriodError, clean_period
from airline_research.ingestion.common.manifest import PeriodRecord
from airline_research.storage import VolumeAccessError
from airline_research.util.paths import (
    VOLUME_ROOT,
    cleaned_table_dir,
    on_time_volume_dir,
    volume_dir,
)


def full_row(source: str, **changes: object) -> dict:
    """A clean row with every text column filled."""
    text = {field.name: "x" for field in SCHEMAS[source] if field.type == pa.string()}
    return {**text, **ROWS[source], **changes}


FAULTY = full_row("t100", ORIGIN=" ")


def raw_folder(source: str, period: str) -> str:
    return on_time_volume_dir(period) if source == "on_time" else volume_dir(source, period)


def publish(
    files: FakeFiles, tmp_path: Path, period: str, *, source: str = "t100", row: dict | None = None
) -> str:
    """Publish one raw period holding ``row`` and return the SHA-256 of its data."""
    data = write(tmp_path, source, [row or full_row(source)])
    sha256 = hashlib.sha256(data.read_bytes()).hexdigest()
    record = PeriodRecord(
        period=period,
        file=data.name,
        rows=1,
        sha256=sha256,
        url="https://example.test/period.zip",
        downloaded_at="2024-11-02T14:03:05+00:00",
        source_sha256="ab" * 32,
    )
    storage.upload_data_file(files, data, record, raw_folder(source, period), overwrite=True)
    data.unlink()
    return sha256


def raw_volume(files: FakeFiles) -> dict[str, bytes]:
    return {path: data for path, data in files.stored.items() if path.startswith(VOLUME_ROOT)}


@pytest.mark.parametrize(
    ("source", "periods"),
    [
        ("on_time", ["2020-12", "2021-01"]),
        ("t100", ["2020", "2021"]),
        ("t100_mark", ["2020", "2021"]),
        ("db1b", ["2020Q4", "2021Q1"]),
    ],
)
def test_each_published_period_is_saved_with_the_raw_data_it_was_built_from(
    tmp_path: Path, source: str, periods: list[str]
) -> None:
    files = FakeFiles()
    checksums = [publish(files, tmp_path, period, source=source) for period in periods]

    assert save_source(source, files=files) == periods

    assert table_storage.saved_periods(files, source) == periods
    for period, sha256 in zip(periods, checksums, strict=True):
        folder = cleaned_table_dir(source, period)
        assert len(table_storage.read_table(files, folder)) == 1
        assert table_storage.read_table_record(files, folder).inputs == (
            table_storage.TableInput(folder=raw_folder(source, period), sha256=sha256),
        )


def test_a_period_with_empty_text_columns_is_saved(tmp_path: Path) -> None:
    files = FakeFiles()
    row = ROWS["t100"]
    publish(files, tmp_path, "2020", row=row)

    assert save_source("t100", files=files) == ["2020"]

    saved = table_storage.read_table(files, cleaned_table_dir("t100", "2020"))
    assert saved["region"].dtype == "category"
    assert saved["region"].isna().all()
    cleaned = clean_period("t100", "2020", write(tmp_path, "t100", [row]))
    pd.testing.assert_frame_equal(saved, cleaned)


def test_a_second_save_writes_only_new_and_changed_periods(tmp_path: Path) -> None:
    files = FakeFiles()
    for period in ("2020", "2021"):
        publish(files, tmp_path, period)
    save_source("t100", files=files)

    assert save_source("t100", files=files) == []

    publish(files, tmp_path, "2021", row=full_row("t100", PASSENGERS=8.0))
    publish(files, tmp_path, "2022")

    assert save_source("t100", files=files) == ["2021", "2022"]


def test_a_forced_save_writes_unchanged_periods_again(tmp_path: Path) -> None:
    files = FakeFiles()
    publish(files, tmp_path, "2020")
    save_source("t100", files=files)

    assert save_source("t100", force=True, files=files) == ["2020"]


def test_only_the_named_periods_are_saved(tmp_path: Path) -> None:
    files = FakeFiles()
    for period in ("2020", "2021", "2022"):
        publish(files, tmp_path, period)

    assert save_source("t100", periods=["2022", "2021", "2022"], files=files) == ["2021", "2022"]

    assert table_storage.saved_periods(files, "t100") == ["2021", "2022"]


def test_failed_and_missing_periods_do_not_stop_the_others(tmp_path: Path) -> None:
    files = FakeFiles()
    publish(files, tmp_path, "2018", row=FAULTY)
    publish(files, tmp_path, "2019")
    publish(files, tmp_path, "2021")
    publish(files, tmp_path, "2023")
    files.stored[f"{volume_dir('t100', '2021')}/data.parquet"] = b"damaged"

    with pytest.raises(SaveError) as caught:
        save_source("t100", files=files)

    error = caught.value
    assert error.saved == ["2019", "2023"]
    assert error.missing == ["2020", "2022"]
    assert list(error.failures) == ["2018", "2021"]
    assert isinstance(error.failures["2018"], FaultyPeriodError)
    assert isinstance(error.failures["2021"], storage.ChecksumError)
    assert all(period in str(error) for period in ("2018", "2020", "2021", "2022"))
    assert table_storage.saved_periods(files, "t100") == ["2019", "2023"]


def test_a_gap_alone_is_an_error(tmp_path: Path) -> None:
    files = FakeFiles()
    for period in ("2020Q4", "2021Q2"):
        publish(files, tmp_path, period, source="db1b")

    with pytest.raises(SaveError) as caught:
        save_source("db1b", files=files)

    assert caught.value.missing == ["2021Q1"]
    assert caught.value.failures == {}
    assert caught.value.saved == ["2020Q4", "2021Q2"]


def test_a_named_period_that_is_not_published_is_an_error(tmp_path: Path) -> None:
    files = FakeFiles()
    publish(files, tmp_path, "2020")

    with pytest.raises(SaveError) as caught:
        save_source("t100", periods=["2020", "2024"], files=files)

    assert list(caught.value.failures) == ["2024"]
    assert caught.value.saved == ["2020"]


class WatchingFiles(FakeFiles):
    """Count the period folders in ``local`` each time raw data is downloaded."""

    def __init__(self, local: Path) -> None:
        super().__init__()
        self.local = local
        self.folders: list[int] = []

    def download(self, file_path: str) -> Response:
        if file_path.startswith(VOLUME_ROOT) and file_path.endswith("/data.parquet"):
            self.folders.append(len(list(self.local.glob("raw-*"))))
        return super().download(file_path)


def test_no_local_file_is_left_and_the_raw_volume_is_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = tmp_path / "local"
    local.mkdir()
    files = WatchingFiles(local)
    publish(files, tmp_path, "2020")
    publish(files, tmp_path, "2021", row=FAULTY)
    publish(files, tmp_path, "2022")
    before = raw_volume(files)
    files.folders.clear()
    monkeypatch.setattr(tempfile, "tempdir", str(local))

    with pytest.raises(SaveError):
        save_source("t100", files=files)

    # Only the folder of the period in hand, so each one is removed before the next.
    assert files.folders == [1, 1, 1]
    assert list(local.iterdir()) == []
    assert raw_volume(files) == before


def test_an_unreadable_volume_is_one_error_for_the_whole_save() -> None:
    with pytest.raises(VolumeAccessError):
        save_source("t100", files=UnlistableFiles(PermissionDenied("denied")))


@pytest.mark.parametrize("periods", [None, ["2020"]], ids=["every period", "a named period"])
def test_a_source_with_no_raw_file_is_an_error(tmp_path: Path, periods: list[str] | None) -> None:
    files = FakeFiles()
    publish(files, tmp_path, "2020", source="t100_mark")
    before = dict(files.stored)

    with pytest.raises(SaveError) as caught:
        save_source("t100", periods=periods, files=files)

    assert "t100" in str(caught.value)
    assert "no raw file of it is published in the raw volume" in str(caught.value)
    assert caught.value.failures == {}
    assert caught.value.missing == []
    assert caught.value.saved == []
    assert files.stored == before


def test_an_unknown_source_is_refused() -> None:
    with pytest.raises(ValueError, match="Unknown source"):
        save_source("weather_balloons", files=FakeFiles())
