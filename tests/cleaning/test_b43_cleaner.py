import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.b43 import load_b43
from airline_research.ingestion.b43 import B43_SCHEMA
from airline_research.ingestion.common.manifest import record_period

CLEANED_NAMES = (
    "year carrier_name tail_number aircraft_status operating_status "
    "manufacturer aircraft_type model carrier"
).split()

# Padded, lowercase, blank, null and repeated values: all of them must come back untouched.
ROWS = [
    {"YEAR": 2021, "UNIQUE_CARRIER": " aa ", "TAIL_NUMBER": " n1aa ", "MODEL": ""},
    {"UNIQUE_CARRIER": "", "TAIL_NUMBER": "N2"},
    {"UNIQUE_CARRIER": "", "TAIL_NUMBER": "N2"},
    {},
]

LATER_ROW = {"YEAR": 2022, "UNIQUE_CARRIER": "ZZ", "TAIL_NUMBER": "N3"}


@pytest.fixture
def folder(tmp_path):
    for period, rows in {"2021": ROWS, "2022": [LATER_ROW]}.items():
        table = pa.table(
            {f.name: pa.array([row.get(f.name) for row in rows], type=f.type) for f in B43_SCHEMA},
            schema=B43_SCHEMA,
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

    frame = load_b43(folder, "2021")

    assert snapshot(folder) == before
    assert list(frame.columns) == CLEANED_NAMES
    assert len(frame) == 4
    assert frame["carrier"].tolist() == [" aa ", "", "", None]
    assert frame["tail_number"].tolist() == [" n1aa ", "N2", "N2", None]
    assert frame.loc[0, "model"] == ""


def test_keeps_ingested_types(folder):
    frame = load_b43(folder, "2022", columns=["carrier", "year"])

    assert frame.dtypes.astype(str).to_dict() == {"carrier": "object", "year": "int32"}
    nulls = load_b43(folder, "2021", columns=["year"])["year"]
    pd.testing.assert_series_equal(nulls, pd.Series([2021.0, None, None, None], name="year"))


def test_returns_requested_columns_in_the_requested_order(folder):
    frame = load_b43(folder, "2022", columns=["tail_number", "year", "carrier"])

    assert list(frame.columns) == ["tail_number", "year", "carrier"]
    assert frame.loc[0].tolist() == ["N3", 2022, "ZZ"]


@pytest.mark.parametrize("name", ["UNIQUE_CARRIER", "unique_carrier", "nope"])
def test_unknown_column_name_raises(folder, name):
    with pytest.raises(ValueError, match=name):
        load_b43(folder, "2021", columns=["year", name])


def test_year_not_in_manifest_names_folder_and_year(folder):
    with pytest.raises(ValueError) as raised:
        load_b43(folder, "2024")

    assert str(folder) in str(raised.value)
    assert "2024" in str(raised.value)
