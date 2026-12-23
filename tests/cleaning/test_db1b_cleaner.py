import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.db1b import load_db1b
from airline_research.cleaning.t100 import load_t100
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA

CLEANED_NAMES = (
    "itin_id mkt_id mkt_coupons year quarter origin_airport_id origin_airport_seq_id "
    "origin_city_market_id origin origin_country origin_state_fips origin_state_abr "
    "origin_state_nm origin_wac dest_airport_id dest_airport_seq_id dest_city_market_id dest "
    "dest_country dest_state_fips dest_state_abr dest_state_nm dest_wac airport_group wac_group "
    "tk_carrier_change tk_carrier_group op_carrier_change op_carrier_group reporting_carrier "
    "carrier operating_carrier bulk_fare passengers mkt_fare mkt_distance mkt_distance_group "
    "mkt_miles_flown non_stop_miles itin_geo_type mkt_geo_type"
).split()

# Padded, lowercase, blank, null and repeated values: all of them must come back untouched.
ROWS = [
    {
        "TkCarrier": " aa ",
        "OpCarrier": "MQ",
        "RPCarrier": "OO",
        "Origin": " jfk ",
        "Dest": "LAX",
        "Passengers": 0.0,
        "OriginAirportID": 12478,
        "Year": 2021,
        "Quarter": 1,
    },
    {"TkCarrier": "", "BulkFare": 1.0, "MktFare": -1.0},
    {"TkCarrier": "", "BulkFare": 1.0, "MktFare": -1.0},
    {},
]

LATER_ROW = {"TkCarrier": "ZZ", "Passengers": 2.0, "OriginAirportID": 12478, "Year": 2021}


@pytest.fixture
def folder(tmp_path):
    for period, rows in {"2021Q1": ROWS, "2021Q2": [LATER_ROW]}.items():
        table = pa.table(
            {f.name: pa.array([row.get(f.name) for row in rows], type=f.type) for f in DB1B_SCHEMA},
            schema=DB1B_SCHEMA,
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


def test_returns_every_row_of_the_quarter_untouched(folder):
    frame = load_db1b(folder, "2021Q1")

    assert list(frame.columns) == CLEANED_NAMES
    assert len(frame) == 4
    assert frame["carrier"].tolist() == [" aa ", "", "", None]
    assert frame.loc[0, "operating_carrier"] == "MQ"
    assert frame.loc[0, "reporting_carrier"] == "OO"
    assert frame.loc[0, "origin"] == " jfk "
    assert frame["mkt_fare"].tolist()[1:3] == [-1.0, -1.0]


def test_state_columns_are_named_as_in_t100(folder, tmp_path_factory):
    t100_folder = tmp_path_factory.mktemp("t100")
    staged = t100_folder / ".2021.stage"
    pq.write_table(T100_SCHEMA.empty_table(), staged)
    record_period(t100_folder, "2021", staged, rows=0, url="synthetic", downloaded_at="2024-01-01")

    db1b = load_db1b(folder, "2021Q1").columns
    t100 = load_t100(t100_folder, "2021").columns

    # The two sources order these columns differently; only the names have to agree.
    assert sorted(name for name in db1b if "_state_" in name) == sorted(
        name for name in t100 if "_state_" in name
    )


def test_keeps_ingested_types(folder):
    columns = ["carrier", "passengers", "origin_airport_id", "year"]
    frame = load_db1b(folder, "2021Q2", columns=columns)

    assert frame.dtypes.astype(str).to_dict() == {
        "carrier": "object",
        "passengers": "float64",
        "origin_airport_id": "int64",
        "year": "int32",
    }
    nulls = load_db1b(folder, "2021Q1", columns=["passengers"])["passengers"]
    pd.testing.assert_series_equal(nulls, pd.Series([0.0, None, None, None], name="passengers"))


def test_returns_requested_columns_in_the_requested_order(folder):
    frame = load_db1b(folder, "2021Q1", columns=["year", "operating_carrier", "carrier"])

    assert list(frame.columns) == ["year", "operating_carrier", "carrier"]
    assert frame.loc[0].tolist() == [2021, "MQ", " aa "]


@pytest.mark.parametrize("name", ["TkCarrier", "tk_carrier", "nope"])
def test_unknown_column_name_raises(folder, name):
    with pytest.raises(ValueError, match=name):
        load_db1b(folder, "2021Q1", columns=["year", name])


def test_quarter_not_in_manifest_names_folder_and_quarter(folder):
    with pytest.raises(ValueError) as raised:
        load_db1b(folder, "2024Q3")

    assert str(folder) in str(raised.value)
    assert "2024Q3" in str(raised.value)
