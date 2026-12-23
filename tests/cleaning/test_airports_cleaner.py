import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.airports import load_airports
from airline_research.ingestion.airports import MASTER_SCHEMA, read_master
from airline_research.ingestion.common.manifest import record_period

CLEANED_NAMES = (
    "airport_seq_id airport_id airport display_airport_name display_airport_city_name_full "
    "airport_wac airport_country_name airport_country_code_iso airport_state_name "
    "airport_state_code airport_state_fips city_market_id display_city_market_name_full "
    "latitude longitude utc_local_time_variation airport_start_date airport_thru_date "
    "airport_is_closed airport_is_latest"
).split()

# Padded, lowercase, blank, null, closed, superseded and repeated rows: all must come back.
ROWS = [
    {"AIRPORT_ID": 10001, "AIRPORT": " jfk ", "LATITUDE": 40.5, "AIRPORT_IS_LATEST": 1},
    {"AIRPORT": "", "AIRPORT_IS_CLOSED": 1, "AIRPORT_IS_LATEST": 0},
    {"AIRPORT": "", "AIRPORT_IS_CLOSED": 1, "AIRPORT_IS_LATEST": 0},
    {},
]


def snapshot(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir()}


@pytest.fixture
def folder(tmp_path):
    table = pa.table(
        {f.name: pa.array([row.get(f.name) for row in ROWS], type=f.type) for f in MASTER_SCHEMA},
        schema=MASTER_SCHEMA,
    )
    staged = tmp_path / ".master.stage"
    pq.write_table(table, staged)
    record_period(
        tmp_path,
        "master",
        staged,
        rows=len(ROWS),
        url="synthetic",
        downloaded_at="2024-01-01",
    )
    return tmp_path


def test_returns_every_row_untouched_and_writes_nothing(folder):
    before = snapshot(folder)

    frame = load_airports(folder)

    assert snapshot(folder) == before
    assert list(frame.columns) == CLEANED_NAMES
    assert len(frame) == 4
    assert frame["airport"].tolist() == [" jfk ", "", "", None]
    assert frame["airport_is_latest"].tolist()[:3] == [1, 0, 0]


def test_keeps_ingested_types(folder):
    frame = load_airports(folder)

    ingested = read_master(folder).dtypes.tolist()
    assert frame.dtypes.tolist() == ingested
    pd.testing.assert_series_equal(
        frame["latitude"], pd.Series([40.5, None, None, None], name="latitude")
    )


def test_returns_requested_columns_in_the_requested_order(folder):
    frame = load_airports(folder, columns=["latitude", "airport"])

    assert list(frame.columns) == ["latitude", "airport"]
    assert frame.loc[0].tolist() == [40.5, " jfk "]


@pytest.mark.parametrize("name", ["AIRPORT", "nope"])
def test_unknown_column_name_raises(folder, name):
    with pytest.raises(ValueError, match=name):
        load_airports(folder, columns=["airport_id", name])


def test_absent_master_raises_the_reader_error(tmp_path):
    with pytest.raises(ValueError) as expected:
        read_master(tmp_path)
    before = snapshot(tmp_path)

    with pytest.raises(ValueError) as raised:
        load_airports(tmp_path)

    assert str(raised.value) == str(expected.value)
    assert snapshot(tmp_path) == before
