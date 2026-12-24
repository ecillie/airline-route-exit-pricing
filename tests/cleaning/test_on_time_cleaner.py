import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.on_time import load_ontime
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.on_time import ON_TIME_SCHEMA

CLEANED_NAMES = (
    "year month marketing_carrier operating_carrier origin dest dep_delay_new dep_del15 "
    "arr_delay_new arr_del15 cancelled diverted"
).split()

# Padded, lowercase, blank, null and repeated values: all of them must come back untouched.
ROWS = [
    {
        "YEAR": 2021,
        "MONTH": 1,
        "MKT_UNIQUE_CARRIER": " aa ",
        "OP_UNIQUE_CARRIER": "MQ",
        "ORIGIN": " jfk ",
        "DEST": "LAX",
        "DEP_DELAY_NEW": 0.0,
        "ARR_DELAY_NEW": -1.0,
        "CANCELLED": 0.0,
    },
    {"MKT_UNIQUE_CARRIER": "", "CANCELLED": 1.0, "DIVERTED": 1.0},
    {"MKT_UNIQUE_CARRIER": "", "CANCELLED": 1.0, "DIVERTED": 1.0},
    {},
]

LATER_ROW = {"YEAR": 2021, "MONTH": 2, "MKT_UNIQUE_CARRIER": "ZZ", "DEP_DELAY_NEW": 2.0}


@pytest.fixture
def folder(tmp_path):
    for period, rows in {"2021-01": ROWS, "2021-02": [LATER_ROW]}.items():
        table = pa.table(
            {
                f.name: pa.array([row.get(f.name) for row in rows], type=f.type)
                for f in ON_TIME_SCHEMA
            },
            schema=ON_TIME_SCHEMA,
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


def test_returns_every_row_of_the_month_untouched(folder):
    frame = load_ontime(folder, "2021-01")

    assert list(frame.columns) == CLEANED_NAMES
    assert len(frame) == 4
    assert frame["marketing_carrier"].tolist() == [" aa ", "", "", None]
    assert frame.loc[0, "operating_carrier"] == "MQ"
    assert frame.loc[0, "origin"] == " jfk "
    assert frame.loc[0, "arr_delay_new"] == -1.0
    assert frame["cancelled"].tolist()[1:3] == [1.0, 1.0]


def test_keeps_ingested_types(folder):
    columns = ["marketing_carrier", "dep_delay_new", "year"]
    frame = load_ontime(folder, "2021-02", columns=columns)

    assert frame.dtypes.astype(str).to_dict() == {
        "marketing_carrier": "object",
        "dep_delay_new": "float64",
        "year": "int32",
    }
    nulls = load_ontime(folder, "2021-01", columns=["dep_delay_new"])["dep_delay_new"]
    pd.testing.assert_series_equal(nulls, pd.Series([0.0, None, None, None], name="dep_delay_new"))


def test_returns_requested_columns_in_the_requested_order(folder):
    frame = load_ontime(folder, "2021-01", columns=["year", "operating_carrier", "origin"])

    assert list(frame.columns) == ["year", "operating_carrier", "origin"]
    assert frame.loc[0].tolist() == [2021, "MQ", " jfk "]


@pytest.mark.parametrize("name", ["MKT_UNIQUE_CARRIER", "mkt_unique_carrier", "nope"])
def test_unknown_column_name_raises(folder, name):
    with pytest.raises(ValueError, match=name):
        load_ontime(folder, "2021-01", columns=["year", name])


def test_month_not_in_manifest_names_folder_and_month(folder):
    with pytest.raises(ValueError) as raised:
        load_ontime(folder, "2024-07")

    assert str(folder) in str(raised.value)
    assert "2024-07" in str(raised.value)
