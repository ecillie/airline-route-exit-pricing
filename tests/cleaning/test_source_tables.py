import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.source_tables import SOURCES, FaultyPeriodError, clean_period
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.on_time import MARKETING_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.ingestion.t100_mark import T100_MARK_SCHEMA

SCHEMAS = {
    "on_time": MARKETING_SCHEMA,
    "t100": T100_SCHEMA,
    "t100_mark": T100_MARK_SCHEMA,
    "db1b": DB1B_SCHEMA,
}
T100_ROW = {
    "ORIGIN": "JFK",
    "DEST": "LAX",
    "UNIQUE_CARRIER": "AA",
    "YEAR": 2021,
    "AIRLINE_ID": 19805,
    "PASSENGERS": 7.0,
}
ROWS = {
    "on_time": {
        "Year": 2021,
        "Month": 3,
        "Origin": "JFK",
        "Dest": "LAX",
        "Marketing_Airline_Network": "AA",
        "Operating_Airline": "MQ",
    },
    "t100": T100_ROW,
    "t100_mark": T100_ROW,
    "db1b": {
        "MktID": 1,
        "Year": 2021,
        "Origin": "JFK",
        "Dest": "LAX",
        "TkCarrier": "AA",
        "OpCarrier": "MQ",
        "RPCarrier": "OO",
        "MktFare": 100.0,
    },
}
CODE_COLUMNS = [
    (source, name)
    for source, names in {
        "on_time": ["Origin", "Dest", "Marketing_Airline_Network", "Operating_Airline"],
        "t100": ["ORIGIN", "DEST", "UNIQUE_CARRIER"],
        "t100_mark": ["ORIGIN", "DEST", "UNIQUE_CARRIER"],
        "db1b": ["Origin", "Dest", "TkCarrier", "OpCarrier", "RPCarrier"],
    }.items()
    for name in names
]


def write(folder, source, rows):
    schema = SCHEMAS[source]
    table = pa.table(
        {f.name: pa.array([row.get(f.name) for row in rows], type=f.type) for f in schema},
        schema=schema,
    )
    path = folder / "period.parquet"
    pq.write_table(table, path)
    return path


def test_names_the_four_sources():
    assert SOURCES == ("on_time", "t100", "t100_mark", "db1b")


def test_an_unknown_source_is_refused(tmp_path):
    data = write(tmp_path, "t100", [ROWS["t100"]])

    with pytest.raises(ValueError, match="^Unknown source: 'p12'$"):
        clean_period("p12", "2021", data)


def test_on_time_keeps_the_columns_in_use_with_int32_year_and_month(tmp_path):
    frame = clean_period("on_time", "2021-03", write(tmp_path, "on_time", [ROWS["on_time"]]))

    assert (
        list(frame.columns)
        == (
            "year month marketing_carrier operating_carrier origin dest dep_delay_new dep_del15 "
            "arr_delay_new arr_del15 cancelled diverted"
        ).split()
    )
    assert frame[["year", "month"]].dtypes.astype(str).tolist() == ["int32", "int32"]
    assert frame.loc[0, ["year", "month", "operating_carrier"]].tolist() == [2021, 3, "MQ"]


@pytest.mark.parametrize(
    ("source", "count", "renamed"),
    [
        ("t100", 45, {"UNIQUE_CARRIER": "carrier", "CARRIER": "bts_carrier"}),
        ("t100_mark", 36, {"UNIQUE_CARRIER": "carrier", "CARRIER": "bts_carrier"}),
        ("db1b", 41, {"TkCarrier": "carrier", "RPCarrier": "reporting_carrier"}),
    ],
)
def test_keeps_every_raw_column_under_its_cleaned_name(tmp_path, source, count, renamed):
    frame = clean_period(source, "p", write(tmp_path, source, [ROWS[source]]))

    assert len(frame.columns) == count
    cleaned = dict(zip(SCHEMAS[source].names, frame.columns, strict=True))
    assert {name: cleaned[name] for name in renamed} == renamed
    assert cleaned["Origin" if source == "db1b" else "ORIGIN"] == "origin"


def test_text_becomes_categories_and_numbers_keep_their_type(tmp_path):
    rows = [ROWS["t100"], ROWS["t100"] | {"AIRLINE_ID": None, "YEAR": 2022}]

    frame = clean_period("t100", "2021", write(tmp_path, "t100", rows))

    assert frame[["carrier", "region", "class"]].dtypes.astype(str).tolist() == ["category"] * 3
    assert frame[["passengers", "year", "airline_id"]].dtypes.astype(str).tolist() == [
        "float64",
        "int32",
        "Int64",
    ]
    assert frame.loc[0, "airline_id"] == 19805
    assert frame["airline_id"].isna().tolist() == [False, True]


def test_keeps_zero_fares_bulk_fares_and_same_airport_markets(tmp_path):
    rows = [
        ROWS["db1b"] | {"MktID": 1, "MktFare": 0.0},
        ROWS["db1b"] | {"MktID": 2, "BulkFare": 1.0},
        ROWS["db1b"] | {"MktID": 3, "Dest": "JFK"},
    ]

    frame = clean_period("db1b", "2021Q1", write(tmp_path, "db1b", rows))

    assert frame["mkt_id"].tolist() == [1, 2, 3]
    assert frame["mkt_id"].dtype == "int64"
    assert frame["mkt_fare"].tolist() == [0.0, 100.0, 100.0]


@pytest.mark.parametrize("code", [None, "", "  "], ids=["missing", "empty", "spaces"])
@pytest.mark.parametrize(("source", "column"), CODE_COLUMNS)
def test_refuses_a_blank_or_missing_code(tmp_path, source, column, code):
    good = ROWS[source]
    data = write(tmp_path, source, [good, good | {column: code, "MktID": 2}])

    with pytest.raises(FaultyPeriodError, match=f"^{source} P1: blank or missing code in 1 rows$"):
        clean_period(source, "P1", data)


@pytest.mark.parametrize("source", ["on_time", "t100", "t100_mark"])
def test_refuses_an_exact_duplicate_row(tmp_path, source):
    data = write(tmp_path, source, [ROWS[source]] * 3)

    with pytest.raises(FaultyPeriodError, match=f"^{source} P1: exact duplicate in 2 rows$"):
        clean_period(source, "P1", data)


def test_rows_that_differ_only_in_a_dropped_column_are_not_duplicates(tmp_path):
    rows = [ROWS["on_time"] | {"Tail_Number": "N1"}, ROWS["on_time"] | {"Tail_Number": "N2"}]

    assert len(clean_period("on_time", "2021-03", write(tmp_path, "on_time", rows))) == 2


def test_refuses_a_repeated_market_id(tmp_path):
    data = write(tmp_path, "db1b", [ROWS["db1b"], ROWS["db1b"] | {"MktFare": 5.0}])

    with pytest.raises(FaultyPeriodError, match="^db1b 2021Q1: repeated market ID in 1 rows$"):
        clean_period("db1b", "2021Q1", data)
