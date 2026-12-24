import socket

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.t100 import load_t100
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.t100 import T100_SCHEMA

CLEANED_NAMES = (
    "departures_scheduled departures_performed payload seats passengers freight mail "
    "distance ramp_to_ramp air_time carrier airline_id carrier_name "
    "unique_carrier_entity region bts_carrier bts_carrier_name carrier_group carrier_group_new "
    "origin_airport_id origin_airport_seq_id origin_city_market_id origin origin_city_name "
    "origin_state_abr origin_state_fips origin_state_nm origin_wac dest_airport_id "
    "dest_airport_seq_id dest_city_market_id dest dest_city_name dest_state_abr "
    "dest_state_fips dest_state_nm dest_wac aircraft_group aircraft_type aircraft_config "
    "year quarter month distance_group class"
).split()

# Padded, lowercase, blank, null and repeated values: all of them must come back untouched.
ROWS = [
    {
        "UNIQUE_CARRIER": " aa ",
        "UNIQUE_CARRIER_NAME": "unique name",
        "CARRIER": "US",
        "CARRIER_NAME": "bts name",
        "ORIGIN": " jfk ",
        "DEST": "LAX",
        "PASSENGERS": 0.0,
        "AIRLINE_ID": 19805,
        "YEAR": 2019,
    },
    {"UNIQUE_CARRIER": "", "YEAR": 2021},
    {"UNIQUE_CARRIER": "", "YEAR": 2021},
    {},
]


@pytest.fixture
def folder(tmp_path):
    for period, rows in {
        "2021": ROWS,
        "2022": [{"UNIQUE_CARRIER": "ZZ", "AIRLINE_ID": 19805, "YEAR": 2022}],
    }.items():
        table = pa.table(
            {f.name: pa.array([row.get(f.name) for row in rows], type=f.type) for f in T100_SCHEMA},
            schema=T100_SCHEMA,
        )
        staged = tmp_path / f".{period}.stage"
        pq.write_table(table, staged)
        record_period(
            tmp_path,
            period,
            staged,
            rows=len(rows),
            url="synthetic",
            downloaded_at="2024-01-01",
        )
    return tmp_path


def snapshot(folder):
    return {path.name: (path.stat().st_mtime_ns, path.read_bytes()) for path in folder.iterdir()}


def test_returns_every_row_of_the_period_untouched(folder):
    frame = load_t100(folder, "2021")

    assert list(frame.columns) == CLEANED_NAMES
    assert len(frame) == 4
    assert frame["carrier"].tolist() == [" aa ", "", "", None]
    assert frame.loc[0, "carrier_name"] == "unique name"
    assert frame.loc[0, "bts_carrier"] == "US"
    assert frame.loc[0, "bts_carrier_name"] == "bts name"
    assert frame.loc[0, "origin"] == " jfk "


def test_keeps_ingested_types(folder):
    frame = load_t100(folder, "2022", columns=["carrier", "passengers", "airline_id", "year"])

    assert frame.dtypes.astype(str).to_dict() == {
        "carrier": "object",
        "passengers": "float64",
        "airline_id": "int64",
        "year": "int32",
    }
    nulls = load_t100(folder, "2021", columns=["passengers"])["passengers"]
    pd.testing.assert_series_equal(nulls, pd.Series([0.0, None, None, None], name="passengers"))


def test_returns_requested_columns_in_the_requested_order(folder):
    frame = load_t100(folder, "2021", columns=["year", "bts_carrier", "carrier"])

    assert list(frame.columns) == ["year", "bts_carrier", "carrier"]
    assert frame.loc[0].tolist() == [2019, "US", " aa "]


@pytest.mark.parametrize("name", ["UNIQUE_CARRIER", "unique_carrier", "nope"])
def test_unknown_column_name_raises(folder, name):
    with pytest.raises(ValueError, match=name):
        load_t100(folder, "2021", columns=["year", name])


def test_period_not_in_manifest_names_folder_and_period(folder):
    with pytest.raises(ValueError) as raised:
        load_t100(folder, "2024")

    assert str(folder) in str(raised.value)
    assert "2024" in str(raised.value)


def test_loading_changes_no_file_and_opens_no_connection(folder, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network connection attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    before = snapshot(folder)

    load_t100(folder, "2021")

    assert snapshot(folder) == before
