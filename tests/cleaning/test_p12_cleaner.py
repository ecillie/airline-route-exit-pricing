import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.p12 import load_p12
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.p12 import P12_SCHEMA

CLEANED_NAMES = (
    "trans_rev_pax prop_bag res_cancel_fees op_revenues op_expenses "
    "carrier carrier_name unique_carrier_entity region year quarter"
).split()

# Padded, negative, null and repeated values: all of them must come back untouched.
ROWS = [
    {"UNIQUE_CARRIER": " aa ", "OP_REVENUES": -1.0, "YEAR": 2021, "QUARTER": 1},
    {"UNIQUE_CARRIER": "", "OP_REVENUES": 0.0},
    {"UNIQUE_CARRIER": "", "OP_REVENUES": 0.0},
    {},
]

LATER_ROW = {"UNIQUE_CARRIER": "ZZ", "OP_REVENUES": 2.0, "YEAR": 2022, "QUARTER": 1}


@pytest.fixture
def folder(tmp_path):
    for period, rows in {"2021": ROWS, "2022": [LATER_ROW]}.items():
        table = pa.table(
            {f.name: pa.array([row.get(f.name) for row in rows], type=f.type) for f in P12_SCHEMA},
            schema=P12_SCHEMA,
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


def test_returns_every_row_of_the_year_untouched(folder):
    frame = load_p12(folder, "2021")

    assert list(frame.columns) == CLEANED_NAMES
    assert len(frame) == 4
    assert frame["carrier"].tolist() == [" aa ", "", "", None]
    money = pd.Series([-1.0, 0.0, 0.0, None], name="op_revenues")
    pd.testing.assert_series_equal(frame["op_revenues"], money)
    assert load_p12(folder, "2022")["carrier"].tolist() == ["ZZ"]


def test_keeps_ingested_types(folder):
    frame = load_p12(folder, "2022", columns=["carrier", "op_revenues", "year", "quarter"])

    assert frame.dtypes.astype(str).to_dict() == {
        "carrier": "object",
        "op_revenues": "float64",
        "year": "int32",
        "quarter": "int32",
    }


def test_returns_requested_columns_in_the_requested_order(folder):
    frame = load_p12(folder, "2021", columns=["year", "op_revenues", "carrier"])

    assert list(frame.columns) == ["year", "op_revenues", "carrier"]
    assert frame.loc[0].tolist() == [2021, -1.0, " aa "]


@pytest.mark.parametrize("name", ["UNIQUE_CARRIER", "unique_carrier", "nope"])
def test_unknown_column_name_raises(folder, name):
    with pytest.raises(ValueError, match=name):
        load_p12(folder, "2021", columns=["year", name])


def test_year_not_in_manifest_names_folder_and_year(folder):
    with pytest.raises(ValueError) as raised:
        load_p12(folder, "2024")

    assert str(folder) in str(raised.value)
    assert "2024" in str(raised.value)


def test_loading_leaves_the_folder_unchanged(folder):
    before = snapshot(folder)

    load_p12(folder, "2021")

    assert snapshot(folder) == before
