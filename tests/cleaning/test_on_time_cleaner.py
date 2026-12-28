import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.on_time import load_ontime
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.on_time import MARKETING_SCHEMA

CLEANED_NAMES = (
    "year month marketing_carrier operating_carrier origin dest dep_delay_new dep_del15 "
    "arr_delay_new arr_del15 cancelled diverted"
).split()

# Padded, lowercase, blank, null and repeated values: all of them must come back untouched.
ROWS = [
    {
        "Year": 2021,
        "Month": 1,
        "Marketing_Airline_Network": " aa ",
        "Operating_Airline": "MQ",
        "Origin": " jfk ",
        "Dest": "LAX",
        "DepDelayMinutes": 0.0,
        "ArrDelayMinutes": -1.0,
        "DepDelay": -7.0,
        "ArrDelay": -9.0,
        "IATA_Code_Marketing_Airline": "XX",
        "IATA_Code_Operating_Airline": "YY",
        "Cancelled": 0.0,
    },
    {"Marketing_Airline_Network": "", "Cancelled": 1.0, "Diverted": 1.0},
    {"Marketing_Airline_Network": "", "Cancelled": 1.0, "Diverted": 1.0},
    {},
]

LATER_ROW = {"Year": 2021, "Month": 2, "Marketing_Airline_Network": "ZZ", "DepDelayMinutes": 2.0}


@pytest.fixture
def folder(tmp_path):
    for period, rows in {"2021-01": ROWS, "2021-02": [LATER_ROW]}.items():
        table = pa.table(
            {
                f.name: pa.array([row.get(f.name) for row in rows], type=f.type)
                for f in MARKETING_SCHEMA
            },
            schema=MARKETING_SCHEMA,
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
    assert frame.loc[0, "dep_delay_new"] == 0.0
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
    month = load_ontime(folder, "2021-02", columns=["month"])["month"]
    assert month.dtype == "int32"
    nulls = load_ontime(folder, "2021-01", columns=["dep_delay_new"])["dep_delay_new"]
    pd.testing.assert_series_equal(nulls, pd.Series([0.0, None, None, None], name="dep_delay_new"))


def test_returns_requested_columns_in_the_requested_order(folder):
    frame = load_ontime(folder, "2021-01", columns=["year", "operating_carrier", "origin"])

    assert list(frame.columns) == ["year", "operating_carrier", "origin"]
    assert frame.loc[0].tolist() == [2021, "MQ", " jfk "]


def test_reads_only_the_requested_columns_from_the_file(folder, monkeypatch):
    read_table = pq.read_table
    asked = []

    def spy(path, *, columns):
        asked.append(columns)
        return read_table(path, columns=columns)

    monkeypatch.setattr(pq, "read_table", spy)

    load_ontime(folder, "2021-01", columns=["operating_carrier", "arr_delay_new"])

    assert asked == [["Operating_Airline", "ArrDelayMinutes"]]


def test_a_file_lacking_a_needed_column_names_it(folder):
    path = folder / "2021-01.parquet"
    pq.write_table(pq.read_table(path).drop_columns(["DepDelayMinutes"]), path)

    with pytest.raises(ValueError, match="has no column DepDelayMinutes$"):
        load_ontime(folder, "2021-01", columns=["year", "dep_delay_new"])


@pytest.mark.parametrize("name", ["MKT_UNIQUE_CARRIER", "mkt_unique_carrier", "nope"])
def test_unknown_column_name_raises(folder, name):
    with pytest.raises(ValueError, match=name):
        load_ontime(folder, "2021-01", columns=["year", name])


def test_month_not_in_manifest_names_folder_and_month(folder):
    with pytest.raises(ValueError) as raised:
        load_ontime(folder, "2024-07")

    assert str(folder) in str(raised.value)
    assert "2024-07" in str(raised.value)
