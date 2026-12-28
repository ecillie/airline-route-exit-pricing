"""Pin the exact frames route_exits' monthly loaders return, row filters included.

Fixtures are typed Parquet written through the real ingestion schemas and manifest, with messy
values (null, blank, padded, lowercase) and a row for each filter to drop. Dropped rows carry
loud values or keys of their own, so a filter that stops applying changes a pinned frame. Some
pinned results are quirks, such as a blank airport surviving as ``""``; they are current
behaviour.
"""

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.on_time import MARKETING_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.route_exits import data as route_data
from airline_research.route_exits.domain import MonthlyExitOptions

NA = pd.NA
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


def expect(dtypes, rows):
    """Build the literal frame: ``dtypes`` gives column order and dtype, ``rows`` the values."""
    return pd.DataFrame(rows, columns=list(dtypes)).astype(dtypes)


def assert_pinned(actual, expected):
    pd.testing.assert_frame_equal(actual, expected, check_exact=True)


def month(value):
    return pd.Period(value, freq="M")


FEB, MAR, JAN_22 = month("2021-02"), month("2021-03"), month("2022-01")


# ------------------------------------------------------------------------- operator (T-100)


def segment(origin, destination, carrier, departures, seats, passengers, **changes):
    row = {
        "YEAR": 2021,
        "MONTH": 3,
        "CLASS": "F",
        "ORIGIN": origin,
        "DEST": destination,
        "UNIQUE_CARRIER": carrier,
        "DEPARTURES_PERFORMED": departures,
        "SEATS": seats,
        "PASSENGERS": passengers,
    }
    return row | changes


def loud(origin="ORD", destination="ATL", carrier="AA", **changes):
    return segment(origin, destination, carrier, 9000.0, 9000.0, 9000.0, **changes)


T100_2021 = [
    segment("DFW", "AUS", "WN", None, 100.0, 50.0),
    segment("DFW", "AUS", "DL", 5.0, 500.0, 400.0),
    # Null origin city and carrier name: a later row of the group supplies them.
    segment("ORD", "ATL", "AA", 10.0, 1000.0, 800.0, DEST_CITY_NAME="Atlanta, GA"),
    segment(
        " atl ",
        "ord ",
        " aa ",
        5.0,
        500.0,
        400.0,
        CLASS=" f ",
        UNIQUE_CARRIER_NAME=" American ",
        ORIGIN_CITY_NAME=" Atlanta, GA ",
        DEST_CITY_NAME=" Chicago, IL ",
    ),
    segment("ATL", "ORD", "AA", 4.0, 400.0, 300.0, MONTH=2),
    segment("bos", "jfk", " b6 ", 7.0, None, None, ORIGIN_CITY_NAME=" Boston, MA "),
    # Blank (not null) carrier and airport are kept as "".
    segment("ORD", "ATL", "  ", 8.0, 800.0, 700.0),
    segment("  ", "mia", "AA", 6.0, 60.0, 50.0),
    # Each row below is dropped by one filter.
    loud(CLASS="G"),
    loud(CLASS=None),
    loud(CLASS=""),
    loud(MONTH=1),
    loud(origin=None),
    loud(destination=None),
    loud(origin="LAX", destination=" lax "),
    loud(carrier=None),
]
T100_2022 = [
    segment("ORD", "ATL", "AA", 6.0, 600.0, 500.0, YEAR=2022, MONTH=1),
    loud(YEAR=2022, MONTH=2),
]
T100_OTHER_FOLDER = [
    segment(
        "ORD",
        "ATL",
        "AA",
        1.0,
        100.0,
        90.0,
        UNIQUE_CARRIER_NAME="Other Name",
        ORIGIN_CITY_NAME="Chicago B",
        DEST_CITY_NAME="Atlanta B",
    )
]
T100_ROWS_READ = len(T100_2021) + len(T100_2022) + len(T100_OTHER_FOLDER)

T100_DTYPES = {
    "route": "string",
    "airport_1": "string",
    "airport_2": "string",
    "carrier": "string",
    "month": "period[M]",
    "city_1": "string",
    "city_2": "string",
    "carrier_name": "string",
    "departures": "float64",
    "seats": "float64",
    "passengers": "float64",
    "active": "bool",
}


def load_operator(tmp_path, **options):
    first = write_periods(
        tmp_path / "t100",
        T100_SCHEMA,
        # The 2020 and 2023 files are outside the range; their rows would pass every row filter.
        {"2020": [loud()], "2021": T100_2021, "2022": T100_2022, "2023": [loud()]},
    )
    second = write_periods(tmp_path / "t100_other", T100_SCHEMA, {"2021": T100_OTHER_FOLDER})
    return route_data.load_monthly_routes_with_options(
        MonthlyExitOptions(
            t100=(first, second),
            start_month="2021-02",
            end_month="2022-01",
            min_active_departures=5,
            **options,
        )
    )


def test_operator_loader_pins_the_monthly_frame(tmp_path):
    monthly, rows_read = load_operator(tmp_path, service_classes=(" f ",))

    atl_ord = ("ATL-ORD", "ATL", "ORD")
    atlanta_chicago = ("Atlanta, GA", "Chicago, IL", "American")
    # fmt: off
    expected = [
        ("-MIA", "", "MIA", "AA", MAR, NA, NA, NA, 6.0, 60.0, 50.0, True),
        (*atl_ord, "", MAR, NA, NA, NA, 8.0, 800.0, 700.0, True),
        (*atl_ord, "AA", FEB, NA, NA, NA, 4.0, 400.0, 300.0, False),
        (*atl_ord, "AA", MAR, *atlanta_chicago, 16.0, 1600.0, 1290.0, True),
        (*atl_ord, "AA", JAN_22, NA, NA, NA, 6.0, 600.0, 500.0, True),
        ("AUS-DFW", "AUS", "DFW", "DL", MAR, NA, NA, NA, 5.0, 500.0, 400.0, True),
        ("AUS-DFW", "AUS", "DFW", "WN", MAR, NA, NA, NA, 0.0, 100.0, 50.0, False),
        ("BOS-JFK", "BOS", "JFK", "B6", MAR, "Boston, MA", NA, NA, 7.0, 0.0, 0.0, False),
    ]
    # fmt: on
    assert_pinned(monthly, expect(T100_DTYPES, expected))
    assert rows_read == T100_ROWS_READ


def test_operator_loader_pins_directional_routes_of_all_service_classes(tmp_path):
    monthly, rows_read = load_operator(tmp_path, directional=True, all_service_classes=True)

    atl_ord = ("ATL->ORD", "ATL", "ORD")
    ord_atl = ("ORD->ATL", "ORD", "ATL")
    atlanta_chicago = ("Atlanta, GA", "Chicago, IL", "American")
    chicago_atlanta = ("Chicago B", "Atlanta, GA", "Other Name")
    # fmt: off
    expected = [
        ("->MIA", "", "MIA", "AA", MAR, NA, NA, NA, 6.0, 60.0, 50.0, True),
        (*atl_ord, "AA", FEB, NA, NA, NA, 4.0, 400.0, 300.0, False),
        (*atl_ord, "AA", MAR, *atlanta_chicago, 5.0, 500.0, 400.0, True),
        ("BOS->JFK", "BOS", "JFK", "B6", MAR, "Boston, MA", NA, NA, 7.0, 0.0, 0.0, False),
        ("DFW->AUS", "DFW", "AUS", "DL", MAR, NA, NA, NA, 5.0, 500.0, 400.0, True),
        ("DFW->AUS", "DFW", "AUS", "WN", MAR, NA, NA, NA, 0.0, 100.0, 50.0, False),
        (*ord_atl, "", MAR, NA, NA, NA, 8.0, 800.0, 700.0, True),
        (*ord_atl, "AA", MAR, *chicago_atlanta, 27011.0, 28100.0, 27890.0, True),
        (*ord_atl, "AA", JAN_22, NA, NA, NA, 6.0, 600.0, 500.0, True),
    ]
    # fmt: on
    assert_pinned(monthly, expect(T100_DTYPES, expected))
    assert rows_read == T100_ROWS_READ


# ----------------------------------------------------------------------- marketing (on-time)


def flight(origin, destination, marketing, operating, cancelled=0.0, month=2):
    return {
        "Year": 2021,
        "Month": month,
        "Origin": origin,
        "Dest": destination,
        "Marketing_Airline_Network": marketing,
        "Operating_Airline": operating,
        "Cancelled": cancelled,
    }


ONTIME_FEB = [
    flight("bos", "jfk", "zz", "zz"),
    flight("ORD", "ATL", " dl ", "oo", cancelled=1.0),
    flight("ORD", "ATL", "AA", "MQ"),
    flight(" atl ", "ord ", " aa ", " mq ", cancelled=None),
    flight("ORD", "ATL", "AA", "MQ", cancelled=1.0),
    flight("ORD", "ATL", "AA", "AA"),
    # Blank (not null) codes are kept as "".
    flight("  ", "mia", "AA", "AA"),
    flight("ORD", "ATL", "  ", "  "),
    # Each row below is dropped by one filter.
    flight("ORD", "ATL", "AA", "MQ", month=1),
    flight(None, "ATL", "AA", "MQ"),
    flight("ORD", None, "AA", "MQ"),
    flight("LAX", " lax ", "AA", "MQ"),
    flight("ORD", "ATL", None, "MQ"),
    flight("ORD", "ATL", "AA", None),
]
ONTIME_MAR = [
    flight("ORD", "ATL", "AA", "MQ", month=3),
    flight("ATL", "ORD", "AA", "MQ", month=3),
    flight("ORD", "ATL", "AA", "MQ", month=4),
]

DETAIL_DTYPES = {
    "route": "string",
    "airport_1": "string",
    "airport_2": "string",
    "carrier": "string",
    "operator": "string",
    "month": "period[M]",
    "flights": "int64",
    "performed_flights": "int64",
}
MARKETING_DTYPES = {
    "route": "string",
    "airport_1": "string",
    "airport_2": "string",
    "carrier": "string",
    "month": "period[M]",
    "departures": "int64",
    "scheduled_flights": "int64",
    "carrier_name": "object",
    "city_1": "object",
    "city_2": "object",
    "seats": "float64",
    "passengers": "float64",
    "active": "bool",
}


def marketing_row(route, carrier, when, departures, scheduled, name, active):
    """One monthly row; cities, seats and passengers are always missing in this loader."""
    return (*route, carrier, when, departures, scheduled, name, NA, NA, NAN, NAN, active)


def load_marketing(tmp_path, **options):
    # The January and April files are outside the range; their rows are dated inside it.
    outside = [flight("ORD", "ATL", "AA", "MQ")]
    folder = write_periods(
        tmp_path / "on_time",
        MARKETING_SCHEMA,
        {"2021-01": outside, "2021-02": ONTIME_FEB, "2021-03": ONTIME_MAR, "2021-04": outside},
    )
    return route_data.load_marketing_monthly_routes_with_options(
        MonthlyExitOptions(
            marketing_data=folder,
            start_month="2021-02",
            end_month="2021-03",
            min_active_departures=2,
            **options,
        )
    )


def test_marketing_loader_pins_the_monthly_and_operator_frames(tmp_path):
    monthly, operator_detail, rows_read = load_marketing(tmp_path)

    mia = ("-MIA", "", "MIA")
    atl_ord = ("ATL-ORD", "ATL", "ORD")
    bos_jfk = ("BOS-JFK", "BOS", "JFK")
    assert_pinned(
        monthly,
        expect(
            MARKETING_DTYPES,
            [
                marketing_row(mia, "AA", FEB, 1, 1, "American Airlines", False),
                marketing_row(atl_ord, "", FEB, 1, 1, NAN, False),
                marketing_row(atl_ord, "AA", FEB, 3, 4, "American Airlines", True),
                marketing_row(atl_ord, "AA", MAR, 2, 2, "American Airlines", True),
                marketing_row(atl_ord, "DL", FEB, 0, 1, "Delta Air Lines", False),
                marketing_row(bos_jfk, "ZZ", FEB, 1, 1, NAN, False),
            ],
        ),
    )
    assert_pinned(
        operator_detail,
        expect(
            DETAIL_DTYPES,
            [
                (*mia, "AA", "AA", FEB, 1, 1),
                (*atl_ord, "", "", FEB, 1, 1),
                (*atl_ord, "AA", "AA", FEB, 1, 1),
                (*atl_ord, "AA", "MQ", FEB, 3, 2),
                (*atl_ord, "AA", "MQ", MAR, 2, 2),
                (*atl_ord, "DL", "OO", FEB, 1, 0),
                (*bos_jfk, "ZZ", "ZZ", FEB, 1, 1),
            ],
        ),
    )
    assert rows_read == len(ONTIME_FEB) + len(ONTIME_MAR)


def test_marketing_loader_pins_directional_routes(tmp_path):
    monthly, operator_detail, rows_read = load_marketing(tmp_path, directional=True)

    mia = ("->MIA", "", "MIA")
    atl_ord = ("ATL->ORD", "ATL", "ORD")
    bos_jfk = ("BOS->JFK", "BOS", "JFK")
    ord_atl = ("ORD->ATL", "ORD", "ATL")
    assert_pinned(
        monthly,
        expect(
            MARKETING_DTYPES,
            [
                marketing_row(mia, "AA", FEB, 1, 1, "American Airlines", False),
                marketing_row(atl_ord, "AA", FEB, 1, 1, "American Airlines", False),
                marketing_row(atl_ord, "AA", MAR, 1, 1, "American Airlines", False),
                marketing_row(bos_jfk, "ZZ", FEB, 1, 1, NAN, False),
                marketing_row(ord_atl, "", FEB, 1, 1, NAN, False),
                marketing_row(ord_atl, "AA", FEB, 2, 3, "American Airlines", True),
                marketing_row(ord_atl, "AA", MAR, 1, 1, "American Airlines", False),
                marketing_row(ord_atl, "DL", FEB, 0, 1, "Delta Air Lines", False),
            ],
        ),
    )
    assert_pinned(
        operator_detail,
        expect(
            DETAIL_DTYPES,
            [
                (*mia, "AA", "AA", FEB, 1, 1),
                (*atl_ord, "AA", "MQ", FEB, 1, 1),
                (*atl_ord, "AA", "MQ", MAR, 1, 1),
                (*bos_jfk, "ZZ", "ZZ", FEB, 1, 1),
                (*ord_atl, "", "", FEB, 1, 1),
                (*ord_atl, "AA", "AA", FEB, 1, 1),
                (*ord_atl, "AA", "MQ", FEB, 2, 1),
                (*ord_atl, "AA", "MQ", MAR, 1, 1),
                (*ord_atl, "DL", "OO", FEB, 1, 0),
            ],
        ),
    )
    assert rows_read == len(ONTIME_FEB) + len(ONTIME_MAR)
