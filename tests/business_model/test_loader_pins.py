"""Pin the exact frames business_model's loaders return, row filters included.

Fixtures are typed Parquet written through the real ingestion schemas and manifest, with messy
values (null, blank, padded, lowercase) and one row for each filter to drop. Dropped rows carry
loud values, so a filter that stops applying changes a pinned number. Some pinned results are
quirks, such as a blank T-100 carrier surviving as ``""``; they are current behaviour.
"""

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.business_model import data as business_data
from airline_research.ingestion.b43 import B43_SCHEMA
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.custom import ingest_custom
from airline_research.ingestion.custom.schema import CBD_SCHEMA
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.on_time import MARKETING_SCHEMA
from airline_research.ingestion.p6 import P6_SCHEMA
from airline_research.ingestion.p10 import P10_SCHEMA
from airline_research.ingestion.p12 import P12_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA

NAN = float("nan")


def write_periods(folder, schema, periods):
    """Record each period's rows (dicts by schema name; absent means null) as typed Parquet."""
    folder.mkdir(parents=True, exist_ok=True)
    for period, rows in periods.items():
        table = pa.table(
            {f.name: pa.array([row.get(f.name) for row in rows], type=f.type) for f in schema},
            schema=schema,
        )
        staged = folder / f".{period}.stage"
        pq.write_table(table, staged)
        record_period(
            folder, period, staged, rows=len(rows), url="synthetic", downloaded_at="2024-01-01"
        )
    return folder


def expect(dtypes, rows, index=None):
    """Build the literal frame: ``dtypes`` gives column order and dtype, ``rows`` the values."""
    return pd.DataFrame(rows, columns=list(dtypes), index=index).astype(dtypes)


def assert_pinned(actual, expected):
    pd.testing.assert_frame_equal(actual, expected, check_exact=True)


# ------------------------------------------------------------------------------------ T-100


def segment(carrier, origin, destination, departures, **changes):
    row = {
        "YEAR": 2021,
        "CLASS": "F",
        "UNIQUE_CARRIER": carrier,
        "UNIQUE_CARRIER_NAME": "AA Inc.",
        "ORIGIN": origin,
        "DEST": destination,
        "DEPARTURES_PERFORMED": departures,
        "SEATS": None if departures is None else departures * 10,
        "PASSENGERS": None if departures is None else departures * 8,
        "DISTANCE": 100.0,
        "AIR_TIME": None if departures is None else departures * 6,
    }
    return row | changes


T100_2021 = [
    segment("AA", "ATL", "ORD", 60.0),
    segment(" aa ", " atl ", "ord ", 5.0, CLASS=" f ", UNIQUE_CARRIER_NAME=" AA Inc. "),
    segment("AA", "BOS", "ORD", 50.0),
    segment("AA", "CLT", "ORD", 40.0),
    segment("AA", "DEN", "ORD", 30.0),
    segment("AA", "EWR", "ORD", 20.0),
    # Sixth-busiest origin: outside the top five. Its null measures count as nothing.
    segment("AA", "FLL", "ORD", 10.0, SEATS=None, PASSENGERS=None, AIR_TIME=None),
    # Below min_departures.
    segment("DL", "ATL", "MCO", 9.0, UNIQUE_CARRIER_NAME="Delta"),
    # Blank name of a known carrier takes the default name; exactly min_departures stays.
    segment(" b6 ", "jfk", "bos", 10.0, UNIQUE_CARRIER_NAME=""),
    # Blank (not null) carrier and origin are kept as "".
    segment("  ", "  ", "MIA", 12.0, UNIQUE_CARRIER_NAME="Blank Co"),
    # Unknown carrier without a name: counted in rows_kept, then lost in the grouping.
    segment("XX", "X00", "ORD", 1000.0, UNIQUE_CARRIER_NAME=None),
    # Every row below is dropped by one filter.
    segment("AA", "X01", "ORD", 1000.0, CLASS="G"),
    segment("AA", "X02", "ORD", 1000.0, CLASS=None),
    segment("AA", "X03", "ORD", 1000.0, CLASS=""),
    segment("AA", "X04", "ORD", 1000.0, YEAR=None),
    segment("AA", "X05", "ORD", 1000.0, YEAR=2019),
    segment("AA", "X06", "ORD", 1000.0, YEAR=2030),
    segment(None, "X07", "ORD", 1000.0),
    segment("AA", None, "X08", 1000.0),
    segment("AA", "X09", None, 1000.0),
    segment("AA", "X10", "ORD", None),
    segment("AA", "X11", "ORD", 0.0),
    segment("AA", "X12", "ORD", 1000.0, DISTANCE=None),
    segment("AA", "X13", "ORD", 1000.0, DISTANCE=0.0),
]


@pytest.fixture
def t100_folder(tmp_path):
    return write_periods(
        tmp_path / "t100",
        T100_SCHEMA,
        {
            "2020": [segment("AA", "Y20", "ORD", 1000.0, YEAR=2021)],
            "2021": T100_2021,
            "2024": [segment("AA", "ORD", "ATL", 732.0, YEAR=2024)],
            "2025": [segment("AA", "Y25", "ORD", 1000.0, YEAR=2024)],
        },
    )


T100_TOTAL_DTYPES = {
    "carrier": "string",
    "carrier_name": "string",
    "year": "int64",
    "departures": "float64",
    "passengers": "float64",
    "asm": "float64",
    "rpm": "float64",
    "departure_miles": "float64",
    "air_time_minutes": "float64",
    "origin_airports": "int64",
    "total_destinations": "int64",
    "days_in_year": "float64",
    "network_density_departures_per_airport_day": "float64",
    "average_sector_miles": "float64",
    "load_factor_pct": "float64",
    "aircraft_hours": "float64",
}
T100_TOP_DTYPES = {
    "carrier": "string",
    "carrier_name": "string",
    "year": "int64",
    "airport": "string",
    "departures": "float64",
    "airport_rank": "float64",
}
# fmt: off
AA_2021 = ("AA", "AA Inc.", 2021, 215.0, 1640.0, 205000.0, 164000.0, 21500.0, 1230.0,
           6, 7, 365.0, 215 / 6 / 365, 100.0, 80.0, 20.5)
AA_2024 = ("AA", "AA Inc.", 2024, 732.0, 5856.0, 732000.0, 585600.0, 73200.0, 4392.0,
           1, 2, 366.0, 2.0, 100.0, 80.0, 73.2)
BLANK = ("", "Blank Co", 2021, 12.0, 96.0, 12000.0, 9600.0, 1200.0, 72.0,
         1, 2, 365.0, 12 / 365, 100.0, 80.0, 1.2)
B6 = ("B6", "JetBlue Airways", 2021, 10.0, 80.0, 10000.0, 8000.0, 1000.0, 60.0,
      1, 2, 365.0, 10 / 365, 100.0, 80.0, 1.0)
AA_TOP = [
    ("AA", "AA Inc.", 2021, "ATL", 65.0, 1.0),
    ("AA", "AA Inc.", 2021, "BOS", 50.0, 2.0),
    ("AA", "AA Inc.", 2021, "CLT", 40.0, 3.0),
    ("AA", "AA Inc.", 2021, "DEN", 30.0, 4.0),
    ("AA", "AA Inc.", 2021, "EWR", 20.0, 5.0),
    ("AA", "AA Inc.", 2024, "ORD", 732.0, 1.0),
]
# fmt: on


def test_load_t100_pins_totals_top_airports_and_counts(t100_folder):
    totals, top, stats = business_data.summarize_t100_carrier_years(
        [t100_folder], start_year=2021, end_year=2024, carriers=None, min_departures=10
    )

    assert_pinned(totals, expect(T100_TOTAL_DTYPES, [BLANK, AA_2021, AA_2024, B6]))
    assert_pinned(
        top,
        expect(
            T100_TOP_DTYPES,
            [
                ("", "Blank Co", 2021, "", 12.0, 1.0),
                *AA_TOP,
                ("B6", "JetBlue Airways", 2021, "JFK", 10.0, 1.0),
            ],
            index=[0, 1, 2, 3, 4, 5, 7, 8],
        ),
    )
    assert stats == {"files": 2, "rows_read": len(T100_2021) + 1, "rows_kept": 12}


def test_load_t100_pins_the_carrier_filter(t100_folder):
    totals, top, stats = business_data.summarize_t100_carrier_years(
        [t100_folder], start_year=2021, end_year=2024, carriers={"AA"}, min_departures=10
    )

    assert_pinned(totals, expect(T100_TOTAL_DTYPES, [AA_2021, AA_2024]))
    assert_pinned(top, expect(T100_TOP_DTYPES, AA_TOP, index=[0, 1, 2, 3, 4, 6]))
    assert stats == {"files": 2, "rows_read": len(T100_2021) + 1, "rows_kept": 8}


# ------------------------------------------------------------------------ Form 41 P-1.2, P-6


def filing(carrier, quarter, region="D", year=2021, name="AA Inc.", **values):
    return {
        "UNIQUE_CARRIER": carrier,
        "UNIQUE_CARRIER_NAME": name,
        "REGION": region,
        "QUARTER": quarter,
        "YEAR": year,
        **values,
    }


def money_periods(values):
    """P-1.2 and P-6 fixtures; ``values(amount)`` fills the schedule's money columns."""
    loud = values(900.0)
    ua = dict.fromkeys(loud, 1.0)
    ua[next(reversed(ua))] = None
    rows = [
        filing("AA", 1, **values(1.0)),
        filing(" aa ", 2, region=" d ", name=" AA Inc. ", **values(1.0)),
        filing("AA", 3, region="domestic", **values(1.0)),
        filing("aa", 4, region="US Domestic ", **values(1.0)),
        *[filing("DL", q, name=None, **values(1.0)) for q in (1, 2, 3, None)],
        *[filing("UA", q, name="United", **ua) for q in (1, 2, 3, 4)],
        filing("AA", 1, region="I", **loud),
        filing("AA", 1, region=None, **loud),
        filing("AA", 1, region="", **loud),
        filing("AA", 1, year=None, **loud),
        filing("AA", 1, year=2019, **loud),
        filing("AA", 1, year=2030, **loud),
        filing(None, 1, **loud),
        filing("  ", 1, **loud),
        filing("XX", 1, name="", **loud),
    ]
    # No domestic row in 2022, so the file is kept whole, whatever its region says.
    international = [
        filing("WN", q, region=None if q == 4 else "I", year=2022, name="Southwest", **values(2.0))
        for q in (1, 2, 3, 4)
    ]
    outside = [filing("AA", 1, **loud)]
    return {"2020": outside, "2021": rows, "2022": international, "2023": outside}


def p12_money(amount):
    # OP_EXPENSES comes last: it is the column left null for UA.
    names = ("TRANS_REV_PAX", "PROP_BAG", "RES_CANCEL_FEES", "OP_REVENUES", "OP_EXPENSES")
    return {name: amount * rank for rank, name in enumerate(names, start=1)}


P12_DTYPES = {
    "carrier": "string",
    "carrier_name": "string",
    "year": "int64",
    "operating_expense_usd": "float64",
    "passenger_revenue_usd": "float64",
    "operating_revenue_usd": "float64",
    "baggage_fees_usd": "float64",
    "reservation_cancellation_fees_usd": "float64",
    "p12_quarters": "int64",
}
P6_DTYPES = {
    "carrier": "string",
    "carrier_name": "string",
    "year": "int64",
    "personnel_cost_usd": "float64",
    "p6_quarters": "int64",
}
P12_AA = ("AA", "AA Inc.", 2021, 20000.0, 4000.0, 16000.0, 8000.0, 12000.0, 4)
P12_ROWS = [
    P12_AA,
    ("DL", "Delta Air Lines", 2021, NAN, NAN, NAN, NAN, NAN, 3),
    ("UA", "United", 2021, NAN, 4000.0, 4000.0, 4000.0, 4000.0, 4),
    ("WN", "Southwest", 2022, 40000.0, 8000.0, 32000.0, 16000.0, 24000.0, 4),
]


@pytest.mark.parametrize(
    ("carriers", "expected"),
    [(None, P12_ROWS), ({"AA"}, [P12_AA])],
    ids=["all-carriers", "carrier-filter"],
)
def test_load_p12_pins_rows(tmp_path, carriers, expected):
    periods = money_periods(p12_money)
    folder = write_periods(tmp_path / "p12", P12_SCHEMA, periods)

    frame, rows_read = business_data.summarize_p12_carrier_years(
        [folder], start_year=2021, end_year=2022, carriers=carriers
    )

    assert_pinned(frame, expect(P12_DTYPES, expected))
    assert rows_read == len(periods["2021"]) + len(periods["2022"])


P6_ROWS = [
    ("AA", "AA Inc.", 2021, 4000.0, 4),
    ("DL", "Delta Air Lines", 2021, NAN, 3),
    ("UA", "United", 2021, NAN, 4),
    ("WN", "Southwest", 2022, 8000.0, 4),
]


@pytest.mark.parametrize(
    ("carriers", "expected"),
    [(None, P6_ROWS), ({"AA"}, P6_ROWS[:1])],
    ids=["all-carriers", "carrier-filter"],
)
def test_load_p6_pins_rows(tmp_path, carriers, expected):
    periods = money_periods(lambda amount: {"SALARIES_BENEFITS": amount})
    folder = write_periods(tmp_path / "p6", P6_SCHEMA, periods)

    frame, rows_read = business_data.summarize_p6_carrier_years(
        [folder], start_year=2021, end_year=2022, carriers=carriers
    )

    assert_pinned(frame, expect(P6_DTYPES, expected))
    assert rows_read == len(periods["2021"]) + len(periods["2022"])


# ------------------------------------------------------------------------------ Form 41 P-10


def staff(carrier, pilots, other, total, entity="D", year=2021, name="AA Inc."):
    return {
        "YEAR": year,
        "UNIQUE_CARRIER": carrier,
        "UNIQUE_CARRIER_NAME": name,
        "ENTITY": entity,
        "PILOTS_COPILOTS": pilots,
        "OTHER_FLT_PERS": other,
        "TOTAL": total,
    }


P10_2021 = [
    staff("AA", 10, 5, 100),
    staff(" aa ", 20, None, 150, entity=" d ", name=" AA Inc. "),
    staff("aa", 1, 1, 10, entity="domestic"),
    staff("DL", None, 4, 80, name=None),
    staff("UA", None, None, 60, name="United"),
    staff("UA", None, None, None, name="United"),
    staff("AA", 900, 900, 900, entity="I"),
    staff("AA", 900, 900, 900, entity=None),
    staff("AA", 900, 900, 900, entity=""),
    staff("AA", 900, 900, 900, year=None),
    staff("AA", 900, 900, 900, year=2019),
    staff("AA", 900, 900, 900, year=2030),
    staff(None, 900, 900, 900),
    staff("  ", 900, 900, 900),
    staff("XX", 900, 900, 900, name=""),
]
P10_DTYPES = {
    "carrier": "string",
    "carrier_name": "string",
    "year": "int64",
    "total_employees": "float64",
    "pilots_copilots": "float64",
    "other_flight_personnel": "float64",
    "flight_crew_employees": "float64",
}
P10_AA = ("AA", "AA Inc.", 2021, 260.0, 31.0, 6.0, 37.0)
P10_ROWS = [
    P10_AA,
    ("DL", "Delta Air Lines", 2021, 80.0, NAN, 4.0, 4.0),
    ("UA", "United", 2021, 60.0, NAN, NAN, NAN),
    ("WN", "Southwest", 2022, 500.0, 7.0, 3.0, 10.0),
]


@pytest.mark.parametrize(
    ("carriers", "expected"),
    [(None, P10_ROWS), ({"AA"}, [P10_AA])],
    ids=["all-carriers", "carrier-filter"],
)
def test_load_p10_pins_rows(tmp_path, carriers, expected):
    outside = [staff("AA", 900, 900, 900)]
    international = [staff("WN", 7, 3, 500, entity="I", year=2022, name="Southwest")]
    folder = write_periods(
        tmp_path / "p10",
        P10_SCHEMA,
        {"2020": outside, "2021": P10_2021, "2022": international, "2023": outside},
    )

    frame, rows_read = business_data.summarize_p10_carrier_years(
        [folder], start_year=2021, end_year=2022, carriers=carriers
    )

    assert_pinned(frame, expect(P10_DTYPES, expected))
    assert rows_read == len(P10_2021) + len(international)


# ------------------------------------------------------------------------------ Form 41 B-43


def aircraft(carrier, tail, model, operating="Y", status="Operating", year=2021, name="AA Inc."):
    return {
        "YEAR": year,
        "UNIQUE_CARRIER": carrier,
        "UNIQUE_CARRIER_NAME": name,
        "TAIL_NUMBER": tail,
        "MODEL": model,
        "OPERATING_STATUS": operating,
        "AIRCRAFT_STATUS": status,
    }


B43_2021 = [
    aircraft("AA", "N1", "B737-800", operating=" y "),
    # Same tail after cleaning: the first row's model is the one that counts.
    aircraft(" aa ", " n1 ", "A321", name=" AA Inc. "),
    aircraft("AA", "N2", "b737 700", operating="yes"),
    aircraft("AA", "N3", "A321", operating="1", status=None),
    # Counting this repeat of N3 would make B737 the family of three.
    aircraft("AA", " n3 ", "B737-800"),
    aircraft("AA", "N4", "A320", operating="active", status=""),
    aircraft("AA", "N5", None, operating=" operating "),
    aircraft("DL", "D1", "E175", name=""),
    aircraft("DL", "D2", "E190", name=""),
    aircraft("DL", "D3", " e170 ", name=""),
    aircraft("DL", "D4", "B757-200", name=""),
    aircraft("AA", "Z01", "B737-800", operating="N"),
    aircraft("AA", "Z02", "B737-800", operating=None),
    aircraft("AA", "Z03", "B737-800", operating=""),
    aircraft("AA", "Z04", "B737-800", status=" retired "),
    aircraft("AA", "Z05", "B737-800", status="Destroyed"),
    aircraft("AA", "Z06", "B737-800", status="SCRAPPED"),
    aircraft("AA", "Z07", "B737-800", status="stored"),
    aircraft("AA", "Z08", "B737-800", status="Inactive"),
    aircraft("AA", None, "B737-800"),
    aircraft("AA", "  ", "B737-800"),
    # A carrier with no tail number at all must not appear with a count of zero.
    aircraft("NK", None, "A320", name="Spirit"),
    aircraft(None, "Z09", "B737-800"),
    aircraft("  ", "Z10", "B737-800"),
    aircraft("XX", "Z11", "B737-800", name=None),
    aircraft("AA", "Z12", "B737-800", year=None),
    aircraft("AA", "Z13", "B737-800", year=2019),
    aircraft("AA", "Z14", "B737-800", year=2030),
]
# No recognised operating status in this file, so that filter is skipped for it.
B43_2022 = [
    aircraft("AA", "N1", "B737-800", operating="", year=2022),
    aircraft("AA", "N2", "B737-700", operating="N", status=None, year=2022),
    aircraft("AA", "N3", "A320", operating=None, status="Stored", year=2022),
]
B43_DTYPES = {
    "carrier": "string",
    "carrier_name": "string",
    "year": "int64",
    "aircraft_count": "int64",
    "fleet_uniformity_pct": "float64",
}
B43_AA = [("AA", "AA Inc.", 2021, 5, 40.0), ("AA", "AA Inc.", 2022, 2, 100.0)]


@pytest.mark.parametrize(
    ("carriers", "expected"),
    [
        (None, [*B43_AA, ("DL", "Delta Air Lines", 2021, 4, 75.0)]),
        ({"AA"}, B43_AA),
    ],
    ids=["all-carriers", "carrier-filter"],
)
def test_load_b43_pins_rows(tmp_path, carriers, expected):
    outside = [aircraft("AA", "Y1", "A320")]
    folder = write_periods(
        tmp_path / "b43",
        B43_SCHEMA,
        {"2020": outside, "2021": B43_2021, "2022": B43_2022, "2023": outside},
    )

    frame, rows_read = business_data.summarize_b43_carrier_years(
        [folder], start_year=2021, end_year=2022, carriers=carriers
    )

    assert_pinned(frame, expect(B43_DTYPES, expected))
    assert rows_read == len(B43_2021) + len(B43_2022)


# ------------------------------------------------------------------------------------- DB1B


def ticket(carrier, fare, passengers=1.0, year=2021, quarter=1, origin="US", destination="US"):
    return {
        "TkCarrier": carrier,
        "RPCarrier": "ZZ",
        "MktFare": fare,
        "Passengers": passengers,
        "Year": year,
        "Quarter": quarter,
        "OriginCountry": origin,
        "DestCountry": destination,
    }


DB1B_Q1 = [
    ticket("AA", 100.0, 3.0),
    ticket(" aa ", 200.0, origin=" us ", destination="usa"),
    ticket("AA", 300.0, None),  # null passengers weigh one
    ticket("DL", 50.0),
    ticket("  ", 70.0),  # a blank (not null) carrier is kept as ""
    ticket("AA", 9000.0, origin="CA"),
    ticket("AA", 9000.0, destination="mx"),
    ticket("AA", 9000.0, origin=None),
    ticket("AA", 9000.0, destination=""),
    ticket("AA", 9000.0, year=None),
    ticket("AA", 9000.0, year=2019),
    ticket("AA", 9000.0, year=2030),
    ticket("AA", 9000.0, quarter=None),
    ticket(None, 9000.0),
    ticket("AA", 9000.0, 0.0),
    ticket("AA", 9000.0, -1.0),
    ticket("AA", None, 50.0),
]
DB1B_Q2 = [ticket("AA", 200.0, 5.0, quarter=2)]
DB1B_DTYPES = {
    "carrier": "string",
    "year": "int64",
    "db1b_average_fare_usd": "float64",
    "db1b_quarters": "int64",
}
DB1B_AA = ("AA", 2021, 180.0, 2)


@pytest.mark.parametrize(
    ("carriers", "expected"),
    [(None, [("", 2021, NAN, 1), DB1B_AA, ("DL", 2021, NAN, 1)]), ({"AA"}, [DB1B_AA])],
    ids=["all-carriers", "carrier-filter"],
)
def test_load_db1b_pins_rows(tmp_path, carriers, expected):
    outside = [ticket("AA", 9000.0)]
    folder = write_periods(
        tmp_path / "db1b",
        DB1B_SCHEMA,
        {"2020Q4": outside, "2021Q1": DB1B_Q1, "2021Q2": DB1B_Q2, "2022Q1": outside},
    )

    frame, rows_read = business_data.summarize_db1b_carrier_years(
        [folder], start_year=2021, end_year=2021, carriers=carriers, min_quarters=2
    )

    assert_pinned(frame, expect(DB1B_DTYPES, expected))
    assert rows_read == len(DB1B_Q1) + len(DB1B_Q2)


# ---------------------------------------------------------------------------------- On-time


def flight(operating, marketing, dep=0.0, arr=0.0, **changes):
    row = {
        "Year": 2021,
        "Month": 1,
        "Operating_Airline": operating,
        "Marketing_Airline_Network": marketing,
        "DepDel15": dep,
        "ArrDel15": arr,
        "Cancelled": 0.0,
        "Diverted": 0.0,
    }
    return row | changes


def late(**changes):
    return flight("MQ", "AA", 1.0, 1.0, **changes)


ONTIME_JAN = [
    flight("MQ", "AA"),
    flight(" mq ", " aa ", Cancelled=None, Diverted=None),
    late(),
    flight("MQ", "AA", Cancelled=1.0),
    flight("MQ", "UA", Diverted=1.0),
    # A null indicator is not filled from the delay while the file has other indicators.
    flight("MQ", "AA", None, 1.0, DepDelayMinutes=0.0),
    flight("OO", "DL"),
    flight("  ", "  "),
    late(Year=None),
    late(Year=2019),
    late(Year=2030),
    late(Month=None),
    flight(None, None, 1.0, 1.0),
]
ONTIME_FEB = [flight("mq", "aa", Month=2)]
# No DEP_DEL15 or ARR_DEL15 at all: 15 minutes of delay or more counts as late.
ONTIME_MAR = [
    flight("MQ", "AA", None, None, Month=3, DepDelayMinutes=14.0, ArrDelayMinutes=15.0),
    flight("MQ", "AA", None, None, Month=3, DepDelayMinutes=15.0, ArrDelayMinutes=14.0),
    flight("MQ", "AA", None, None, Month=3),
]
ONTIME_DTYPES = {
    "carrier": "string",
    "year": "int64",
    "departure_punctuality_pct": "float64",
    "arrival_punctuality_pct": "float64",
    "ontime_months": "int64",
}
BLANK_ONTIME = ("", 2021, NAN, NAN, 1)


@pytest.mark.parametrize(
    ("basis", "carriers", "expected"),
    [
        (
            "operating",
            None,
            [BLANK_ONTIME, ("MQ", 2021, 5 / 7 * 100, 4 / 7 * 100, 3), ("OO", 2021, NAN, NAN, 1)],
        ),
        (
            "marketing",
            None,
            [
                BLANK_ONTIME,
                ("AA", 2021, 4 / 6 * 100, 4 / 7 * 100, 3),
                ("DL", 2021, NAN, NAN, 1),
                ("UA", 2021, NAN, NAN, 1),
            ],
        ),
        ("operating", {"MQ"}, [("MQ", 2021, 5 / 7 * 100, 4 / 7 * 100, 3)]),
        ("marketing", {"AA"}, [("AA", 2021, 4 / 6 * 100, 4 / 7 * 100, 3)]),
    ],
    ids=["operating", "marketing", "operating-filter", "marketing-filter"],
)
def test_load_ontime_pins_rows(tmp_path, basis, carriers, expected):
    outside = [late()]
    folder = write_periods(
        tmp_path / "on_time",
        MARKETING_SCHEMA,
        {
            "2020-12": outside,
            "2021-01": ONTIME_JAN,
            "2021-02": ONTIME_FEB,
            "2021-03": ONTIME_MAR,
            "2022-01": outside,
        },
    )

    frame, rows_read = business_data.summarize_ontime_carrier_years(
        [folder],
        start_year=2021,
        end_year=2021,
        carriers=carriers,
        min_months=2,
        carrier_basis=basis,
    )

    assert_pinned(frame, expect(ONTIME_DTYPES, expected))
    assert rows_read == len(ONTIME_JAN) + len(ONTIME_FEB) + len(ONTIME_MAR)


# -------------------------------------------------------------------------------------- CBD


def test_load_cbd_distances_pins_rows(tmp_path):
    rows = [
        (" aa ", 2021, " dfw ", 10),
        ("AA", 2021, "CLT", 20),
        ("aa", 2021, "PHX", 30),
        ("AA", 2021, "ORD", 40),
        ("AA", 2021, "MIA", 50),
        # None of these match a top airport of the carrier and year.
        ("AA", 2021, "LAX", 9000),
        ("AA", 2022, "DFW", 9000),
        ("AA", "", "DFW", 9000),
        ("", 2021, "DFW", 9000),
        ("AA", 2021, "", 9000),
        # DL has a null distance and UA lacks an airport: four of five is not enough.
        *[("DL", 2021, code, 5) for code in ("ATL", "DTW", "MSP", "SLC")],
        ("DL", 2021, "LAX", ""),
        *[("UA", 2021, code, 1) for code in ("ORD", "DEN", "IAH", "EWR")],
    ]
    lines = [",".join(CBD_SCHEMA.names)]
    lines += [f"{c},,{y},{a},1.0,10.0,{d},,,," for c, y, a, d in rows]
    folder = tmp_path / "custom"
    folder.mkdir()
    csv = folder / "airport_cbd_distances.csv"
    csv.write_text("\n".join(lines) + "\n")
    ingest_custom(csv, folder)
    airports = {
        "AA": ("DFW", "CLT", "PHX", "ORD", "MIA"),
        "DL": ("ATL", "DTW", "MSP", "SLC", "LAX"),
        "UA": ("ORD", "DEN", "IAH", "EWR", "SFO"),
    }
    top = expect(
        {"carrier": "string", "year": "int64", "airport": "string"},
        [(carrier, 2021, code) for carrier, codes in airports.items() for code in codes],
    )

    frame = business_data.match_cbd_distances(folder, top)

    assert_pinned(
        frame,
        expect(
            {
                "carrier": "string",
                "year": "int64",
                "average_top5_airport_cbd_distance_miles": "float64",
            },
            [("AA", 2021, 30.0), ("DL", 2021, NAN), ("UA", 2021, NAN)],
        ),
    )
    assert_pinned(
        business_data.match_cbd_distances(None, top),
        pd.DataFrame(columns=pd.Index(list(frame.columns))),
    )


# ------------------------------------------------------------------------------ no sources


@pytest.mark.parametrize(
    ("loader", "extra", "columns"),
    [
        (
            "summarize_p12_carrier_years",
            {},
            ["carrier", "carrier_name", "year", *list(P12_DTYPES)[3:-1]],
        ),
        (
            "summarize_p6_carrier_years",
            {},
            ["carrier", "carrier_name", "year", "personnel_cost_usd"],
        ),
        (
            "summarize_p10_carrier_years",
            {},
            ["carrier", "carrier_name", "year", *list(P10_DTYPES)[3:-1]],
        ),
        ("summarize_b43_carrier_years", {}, list(B43_DTYPES)),
        ("summarize_db1b_carrier_years", {"min_quarters": 1}, list(DB1B_DTYPES)),
        ("summarize_ontime_carrier_years", {"min_months": 1}, list(ONTIME_DTYPES)),
    ],
)
def test_loaders_pin_the_empty_frame_without_sources(loader, extra, columns):
    frame, rows_read = getattr(business_data, loader)(
        None, start_year=None, end_year=None, carriers=None, **extra
    )

    assert_pinned(frame, pd.DataFrame(columns=pd.Index(columns)))
    assert rows_read == 0
