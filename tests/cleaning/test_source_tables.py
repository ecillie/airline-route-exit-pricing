from datetime import datetime

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.source_tables import SOURCES, FaultyPeriodError, clean_period
from airline_research.ingestion.airports import MASTER_SCHEMA
from airline_research.ingestion.b43 import B43_SCHEMA
from airline_research.ingestion.custom import CBD_SCHEMA
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.gdp import GDP_SCHEMA
from airline_research.ingestion.jet_fuel import JET_FUEL_SCHEMA
from airline_research.ingestion.on_time import MARKETING_SCHEMA
from airline_research.ingestion.p6 import P6_SCHEMA
from airline_research.ingestion.p10 import P10_SCHEMA
from airline_research.ingestion.p12 import P12_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.ingestion.t100_mark import T100_MARK_SCHEMA

SCHEMAS = {
    "on_time": MARKETING_SCHEMA,
    "t100": T100_SCHEMA,
    "t100_mark": T100_MARK_SCHEMA,
    "db1b": DB1B_SCHEMA,
    "p12": P12_SCHEMA,
    "p6": P6_SCHEMA,
    "p10": P10_SCHEMA,
    "b43": B43_SCHEMA,
    "airports": MASTER_SCHEMA,
    "gdp": GDP_SCHEMA,
    "jet_fuel": JET_FUEL_SCHEMA,
    "custom": CBD_SCHEMA,
}
FORM41_ROW = {
    "UNIQUE_CARRIER": "AA",
    "UNIQUE_CARRIER_ENTITY": "01050",
    "REGION": "D",
    "YEAR": 2021,
    "QUARTER": 1,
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
    "p12": FORM41_ROW,
    "p6": FORM41_ROW,
    "p10": {"YEAR": 2021, "UNIQUE_CARRIER": "AA", "ENTITY": "D"},
    "b43": {"YEAR": 2021, "UNIQUE_CARRIER": "AA", "TAIL_NUMBER": "N1"},
    "airports": {"AIRPORT_SEQ_ID": 1247805, "AIRPORT": "JFK"},
    "gdp": {"observation_date": datetime(2021, 1, 1), "gdp": 22000.5},
    "jet_fuel": {"observation_date": datetime(2021, 1, 1), "jet_fuel_price": 1.5},
    "custom": {"carrier": "AA", "year": 2021, "airport": "JFK"},
}
FORM41_KEY = ["UNIQUE_CARRIER", "UNIQUE_CARRIER_ENTITY", "REGION", "YEAR", "QUARTER"]
KEY_COLUMNS = [
    (source, name)
    for source, names in {
        "p12": FORM41_KEY,
        "p6": FORM41_KEY,
        "p10": ["YEAR", "UNIQUE_CARRIER", "ENTITY"],
        "b43": ["YEAR", "UNIQUE_CARRIER", "TAIL_NUMBER"],
        "airports": ["AIRPORT_SEQ_ID"],
        "gdp": ["observation_date"],
        "jet_fuel": ["observation_date"],
        "custom": ["carrier", "year", "airport"],
    }.items()
    for name in names
]
REQUIRED_COLUMNS = KEY_COLUMNS + [
    ("airports", "AIRPORT"),
    ("gdp", "gdp"),
    ("jet_fuel", "jet_fuel_price"),
]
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


def test_names_the_twelve_sources():
    assert SOURCES == (
        *("on_time", "t100", "t100_mark", "db1b"),
        *("p12", "p6", "p10", "b43", "airports", "gdp", "jet_fuel", "custom"),
    )


def test_an_unknown_source_is_refused(tmp_path):
    data = write(tmp_path, "t100", [ROWS["t100"]])

    with pytest.raises(ValueError, match="^Unknown source: 'weather'$"):
        clean_period("weather", "2021", data)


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


@pytest.mark.parametrize(
    ("source", "columns"),
    [
        (
            "p12",
            "trans_rev_pax prop_bag res_cancel_fees op_revenues op_expenses carrier carrier_name "
            "unique_carrier_entity region year quarter",
        ),
        (
            "p6",
            "salaries_benefits carrier carrier_name unique_carrier_entity region year quarter",
        ),
        ("p10", "year carrier carrier_name entity pilots_copilots other_flt_pers total"),
        (
            "b43",
            "year carrier_name tail_number aircraft_status operating_status manufacturer "
            "aircraft_type model carrier",
        ),
        (
            "airports",
            "airport_seq_id airport_id airport display_airport_name "
            "display_airport_city_name_full airport_wac airport_country_name "
            "airport_country_code_iso airport_state_name airport_state_code airport_state_fips "
            "city_market_id display_city_market_name_full latitude longitude "
            "utc_local_time_variation airport_start_date airport_thru_date airport_is_closed "
            "airport_is_latest",
        ),
        ("gdp", "observation_date gdp"),
        ("jet_fuel", "observation_date jet_fuel_price"),
        (
            "custom",
            "carrier carrier_name year airport airport_rank departures distance_to_cbd_miles "
            "notes cbd_name distance_method source_url",
        ),
    ],
)
def test_the_smaller_sources_keep_every_column_and_row(tmp_path, source, columns):
    frame = clean_period(source, "p", write(tmp_path, source, [ROWS[source]]))

    assert list(frame.columns) == columns.split()
    assert len(frame) == 1


@pytest.mark.parametrize(("source", "value"), [("gdp", "gdp"), ("jet_fuel", "jet_fuel_price")])
def test_series_keep_their_dates_and_values(tmp_path, source, value):
    rows = [ROWS[source], {"observation_date": datetime(2021, 4, 1), value: 2.25}]

    frame = clean_period(source, "p", write(tmp_path, source, rows))

    assert frame["observation_date"].dtype == "datetime64[ms]"
    assert frame["observation_date"].tolist() == [
        pd.Timestamp("2021-01-01"),
        pd.Timestamp("2021-04-01"),
    ]
    assert frame[value].tolist() == [ROWS[source][value], 2.25]


@pytest.mark.parametrize("blank", ["", " ", "   "], ids=["empty", "space", "spaces"])
def test_blank_text_is_missing_and_other_text_is_not_trimmed(tmp_path, blank):
    row = ROWS["b43"]
    rows = [
        row | {"OPERATING_STATUS": blank, "MODEL": " A320 "},
        row | {"TAIL_NUMBER": "N2", "OPERATING_STATUS": "Y"},
    ]

    frame = clean_period("b43", "2022", write(tmp_path, "b43", rows))

    assert frame["operating_status"].dtype == "category"
    assert frame["operating_status"].isna().tolist() == [True, False]
    assert frame["operating_status"].cat.categories.tolist() == ["Y"]
    assert frame.loc[0, "model"] == " A320 "


def test_the_flight_and_fare_sources_keep_blank_text(tmp_path):
    data = write(tmp_path, "t100", [ROWS["t100"] | {"REGION": " "}])

    assert clean_period("t100", "2021", data)["region"].tolist() == [" "]


def test_missing_numbers_keep_the_raw_type(tmp_path):
    p12 = clean_period("p12", "2021", write(tmp_path, "p12", [ROWS["p12"]]))
    p10 = clean_period("p10", "2021", write(tmp_path, "p10", [ROWS["p10"]]))

    assert p12["op_revenues"].dtype == "float64"
    assert p12["op_revenues"].isna().all()
    assert p10[["year", "total"]].dtypes.astype(str).tolist() == ["int32", "Int64"]
    assert p10["total"].isna().all()


@pytest.mark.parametrize(("source", "column"), REQUIRED_COLUMNS)
def test_refuses_a_missing_key_or_required_value(tmp_path, source, column):
    data = write(tmp_path, source, [ROWS[source], ROWS[source] | {column: None}])

    with pytest.raises(FaultyPeriodError, match=f"^{source} P1: blank or missing value in 1 rows$"):
        clean_period(source, "P1", data)


@pytest.mark.parametrize("text", ["", "  "], ids=["empty", "spaces"])
@pytest.mark.parametrize(
    ("source", "column"),
    [(s, c) for s, c in REQUIRED_COLUMNS if SCHEMAS[s].field(c).type == pa.string()],
)
def test_refuses_a_blank_key_or_airport_code(tmp_path, source, column, text):
    data = write(tmp_path, source, [ROWS[source], ROWS[source] | {column: text}])

    with pytest.raises(FaultyPeriodError, match=f"^{source} P1: blank or missing value in 1 rows$"):
        clean_period(source, "P1", data)


@pytest.mark.parametrize("source", SOURCES[4:])
def test_refuses_a_repeated_key(tmp_path, source):
    keys = {name for key_source, name in KEY_COLUMNS if key_source == source}
    other = next(field for field in SCHEMAS[source] if field.name not in keys)
    change = "other" if other.type == pa.string() else 9
    data = write(tmp_path, source, [ROWS[source], ROWS[source] | {other.name: change}])

    with pytest.raises(FaultyPeriodError, match=f"^{source} P1: repeated key in 1 rows$"):
        clean_period(source, "P1", data)


@pytest.mark.parametrize(("source", "column"), KEY_COLUMNS)
def test_rows_that_differ_in_one_key_column_are_both_kept(tmp_path, source, column):
    value = ROWS[source][column]
    if isinstance(value, str):
        changed = value + "X"
    elif isinstance(value, datetime):
        changed = value.replace(year=value.year + 1)
    else:
        changed = value + 1
    data = write(tmp_path, source, [ROWS[source], ROWS[source] | {column: changed}])

    assert len(clean_period(source, "p", data)) == 2
