import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.carrier_corrections import correct_carriers
from airline_research.cleaning.source_tables import FaultyPeriodError, clean_period
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.ingestion.t100_mark import T100_MARK_SCHEMA

SCHEMAS = {"t100": T100_SCHEMA, "t100_mark": T100_MARK_SCHEMA}
NAME = "Multi-Aero, Inc. d/b/a Air Choice One"
# A row as BTS published it, and the values it should have had.
FAULTY = {
    "ORIGIN": "STL",
    "DEST": "BRL",
    "YEAR": 2022,
    "MONTH": 7,
    "PASSENGERS": 7.0,
    "CARRIER": "3E",
    "UNIQUE_CARRIER": "",
    "UNIQUE_CARRIER_NAME": "",
    "CARRIER_NAME": "",
    "UNIQUE_CARRIER_ENTITY": "",
    "AIRLINE_ID": None,
    "CARRIER_GROUP": 6,
    "CARRIER_GROUP_NEW": None,
}
RIGHT = {
    "UNIQUE_CARRIER": "3E",
    "UNIQUE_CARRIER_NAME": NAME,
    "CARRIER_NAME": NAME,
    "UNIQUE_CARRIER_ENTITY": "01145",
    "AIRLINE_ID": 21253,
    "CARRIER_GROUP": 1,
    "CARRIER_GROUP_NEW": 6,
}
# Rows the correction must leave alone, although each shares something with a faulty one.
OTHERS = [
    FAULTY | {"CARRIER": "AA"},
    FAULTY | {"CARRIER": None},
    FAULTY | {"UNIQUE_CARRIER": "ZZ"},
]


def raw(source, rows):
    schema = SCHEMAS[source]
    return pa.table(
        {f.name: pa.array([row.get(f.name) for row in rows], type=f.type) for f in schema},
        schema=schema,
    )


def write(folder, source, rows):
    path = folder / "period.parquet"
    pq.write_table(raw(source, rows), path)
    return path


@pytest.mark.parametrize("code", [None, "", "  "], ids=["missing", "empty", "spaces"])
@pytest.mark.parametrize("source", ["t100", "t100_mark"])
def test_fills_in_only_the_carrier_details_of_the_faulty_rows(source, code):
    faulty = FAULTY | {"UNIQUE_CARRIER": code}

    corrected = correct_carriers(source, "2022", raw(source, [*OTHERS, faulty]))

    assert corrected.equals(raw(source, [*OTHERS, faulty | RIGHT]), check_metadata=True)


@pytest.mark.parametrize("source", ["t100", "t100_mark"])
def test_cleans_the_2022_rows_that_would_otherwise_be_refused(tmp_path, source):
    frame = clean_period(source, "2022", write(tmp_path, source, [FAULTY]))

    cleaned = {
        "carrier": "3E",
        "carrier_name": NAME,
        "bts_carrier_name": NAME,
        "unique_carrier_entity": "01145",
        "airline_id": 21253,
        "carrier_group": 1,
        "carrier_group_new": 6,
    }
    assert frame.loc[0, list(cleaned)].to_dict() == cleaned
    assert frame[["airline_id", "carrier_group_new"]].dtypes.astype(str).tolist() == ["int64"] * 2


@pytest.mark.parametrize(
    ("period", "change"),
    [("2021", {}), ("2023", {}), ("2022", {"CARRIER": "AA"}), ("2022", {"CARRIER": None})],
    ids=["2021", "2023", "other-carrier", "no-carrier"],
)
@pytest.mark.parametrize("source", ["t100", "t100_mark"])
def test_still_refuses_any_other_blank_carrier_code(tmp_path, source, period, change):
    data = write(tmp_path, source, [FAULTY | change])

    with pytest.raises(FaultyPeriodError, match="blank or missing code in 1 rows$"):
        clean_period(source, period, data)
