import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.p10 import load_p10
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.p10 import P10_SCHEMA

CLEANED_NAMES = ("year carrier carrier_name entity pilots_copilots other_flt_pers total").split()

# Padded, lowercase, blank, null and repeated values: all of them must come back untouched.
ROWS = [
    {"YEAR": 2021, "UNIQUE_CARRIER": " aa ", "UNIQUE_CARRIER_NAME": " american ", "TOTAL": 0},
    {"UNIQUE_CARRIER": "", "PILOTS_COPILOTS": -1},
    {"UNIQUE_CARRIER": "", "PILOTS_COPILOTS": -1},
    {},
]

LATER_ROW = {"YEAR": 2022, "UNIQUE_CARRIER": "ZZ", "TOTAL": 7}


@pytest.fixture
def folder(tmp_path):
    for period, rows in {"2021": ROWS, "2022": [LATER_ROW]}.items():
        table = pa.table(
            {f.name: pa.array([row.get(f.name) for row in rows], type=f.type) for f in P10_SCHEMA},
            schema=P10_SCHEMA,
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
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def test_returns_every_row_of_the_year_untouched(folder):
    before = snapshot(folder)

    frame = load_p10(folder, "2021")

    assert snapshot(folder) == before
    assert list(frame.columns) == CLEANED_NAMES
    assert len(frame) == 4
    assert frame["carrier"].tolist() == [" aa ", "", "", None]
    assert frame.loc[0, "carrier_name"] == " american "
    assert frame["pilots_copilots"].tolist()[1:3] == [-1.0, -1.0]


def test_keeps_ingested_types(folder):
    frame = load_p10(folder, "2022", columns=["carrier", "total", "year"])

    assert frame.dtypes.astype(str).to_dict() == {
        "carrier": "object",
        "total": "int64",
        "year": "int32",
    }
    nulls = load_p10(folder, "2021", columns=["total"])["total"]
    pd.testing.assert_series_equal(nulls, pd.Series([0.0, None, None, None], name="total"))


def test_returns_requested_columns_in_the_requested_order(folder):
    frame = load_p10(folder, "2022", columns=["total", "year", "carrier"])

    assert list(frame.columns) == ["total", "year", "carrier"]
    assert frame.loc[0].tolist() == [7, 2022, "ZZ"]


@pytest.mark.parametrize("name", ["UNIQUE_CARRIER", "unique_carrier", "nope"])
def test_unknown_column_name_raises(folder, name):
    with pytest.raises(ValueError, match=name):
        load_p10(folder, "2021", columns=["year", name])


def test_year_not_in_manifest_names_folder_and_year(folder):
    with pytest.raises(ValueError) as raised:
        load_p10(folder, "2024")

    assert str(folder) in str(raised.value)
    assert "2024" in str(raised.value)
