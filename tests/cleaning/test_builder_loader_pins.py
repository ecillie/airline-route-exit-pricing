"""Pin the exact frames the flights cleaning loaders return.

Fixtures are typed Parquet written through the real ingestion schemas and manifest, with messy
values (null, blank, padded, lowercase) and one row for each filter to drop. Dropped rows carry
loud values, so a filter that stops applying changes a pinned result. Every period a loader reads
gets a filler row (so a skipped period shows). T-100 and DB1B read a fixed range, and the periods
on either side of it hold rows that must never be read. On-Time reads from 2021-01 to the newest
month in its folder, so only the month before holds such a row. Some pinned results are quirks,
such as ``" aa "`` staying apart from ``"AA"``; they are current behaviour.
"""

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning import flights
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.common.periods import expand
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.on_time import MARKETING_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA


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


def expect(dtypes, rows):
    """Build the literal frame: ``dtypes`` gives column order and dtype, ``rows`` the values."""
    return pd.DataFrame(rows, columns=pd.Index(dtypes)).astype(dtypes)


def assert_pinned(actual, expected):
    pd.testing.assert_frame_equal(actual, expected, check_exact=True)


# ------------------------------------------------------------------------------------ T-100


def segment(carrier, origin, destination, *measures, year=2021, quarter=1):
    """``measures``: departures performed and scheduled, seats, passengers, distance, payload."""
    names = (
        "DEPARTURES_PERFORMED",
        "DEPARTURES_SCHEDULED",
        "SEATS",
        "PASSENGERS",
        "DISTANCE",
        "PAYLOAD",
    )
    return {
        "YEAR": year,
        "QUARTER": quarter,
        "UNIQUE_CARRIER": carrier,
        "ORIGIN": origin,
        "DEST": destination,
        **dict(zip(names, measures or (900.0,) * 6, strict=True)),
    }


def filler_segment(year):
    return segment("ZZ", "AAA", "BBB", 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, year=year)


def write_t100(raw, extra_2021):
    periods = {str(year): [filler_segment(year)] for year in range(2021, 2026)}
    periods["2021"] += extra_2021
    periods["2020"] = periods["2026"] = [segment("AA", "JFK", "LAX")]
    write_periods(raw / "t100", T100_SCHEMA, periods)


def test_load_t100_pins_rows(tmp_path):
    write_t100(
        tmp_path,
        [
            segment("AA", "LAX", "JFK", 10.0, 12.0, 1000.0, 800.0, 2475.0, 100.0),
            # The reverse direction joins the same route: sums add, distance and payload average.
            segment("AA", "JFK", "LAX", 30.0, 28.0, 3000.0, 2000.0, 2475.0, 300.0),
            segment("AA", "JFK", "LAX", 1.0, 1.0, 100.0, 80.0, 2475.0, 50.0, quarter=2),
            segment(" aa ", " jfk ", "LAX ", 2.0, 2.0, 200.0, 150.0, 2400.0, 60.0),
            segment("  ", "", "MIA", 3.0, 3.0, 300.0, 250.0, 700.0, 70.0),
            # Null measures sum to zero and average to NaN.
            segment("DL", "ATL", "MCO", None, None, None, None, None, None),
            # Zero departures and a YEAR that differs from the file's period are both kept.
            segment("B6", "ORD", "BOS", 0.0, 4.0, 0.0, 0.0, 867.0, 0.0),
            segment("UA", "ORD", "DEN", 5.0, 5.0, 500.0, 400.0, 888.0, 80.0, year=2019),
            # Dropped: no carrier, or neither airport.
            segment(None, "JFK", "LAX"),
            segment("AA", None, None),
        ],
    )

    frame = flights.build_t100_route_quarters(tmp_path)

    dtypes = {
        "route": "object",
        "airport_1": "object",
        "airport_2": "object",
        "year": "int64",
        "quarter": "int64",
        "carrier": "object",
        "departures": "float64",
        "scheduled_departures": "float64",
        "seats": "float64",
        "t100_passengers": "float64",
        "t100_distance": "float64",
        "payload": "float64",
    }
    nan = float("nan")
    filler = ("AAA-BBB", "AAA", "BBB")
    values = (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
    assert_pinned(
        frame,
        expect(
            dtypes,
            [
                (" jfk -LAX ", " jfk ", "LAX ", 2021, 1, " aa ", 2, 2, 200, 150, 2400, 60),
                ("-MIA", "", "MIA", 2021, 1, "  ", 3, 3, 300, 250, 700, 70),
                (*filler, 2021, 1, "ZZ", *values),
                ("ATL-MCO", "ATL", "MCO", 2021, 1, "DL", 0, 0, 0, 0, nan, nan),
                ("BOS-ORD", "BOS", "ORD", 2021, 1, "B6", 0, 4, 0, 0, 867, 0),
                ("DEN-ORD", "DEN", "ORD", 2019, 1, "UA", 5, 5, 500, 400, 888, 80),
                ("JFK-LAX", "JFK", "LAX", 2021, 1, "AA", 40, 40, 4000, 2800, 2475, 200),
                ("JFK-LAX", "JFK", "LAX", 2021, 2, "AA", 1, 1, 100, 80, 2475, 50),
                *[(*filler, year, 1, "ZZ", *values) for year in (2022, 2023, 2024, 2025)],
            ],
        ),
    )


@pytest.mark.parametrize(
    ("row", "error", "message"),
    [
        (segment("AA", None, "LAX"), TypeError, "not supported between"),
        (segment("AA", "JFK", None), TypeError, "not supported between"),
        (segment("AA", "JFK", "LAX", year=None), ValueError, "non-finite"),
        (segment("AA", "JFK", "LAX", quarter=None), ValueError, "non-finite"),
    ],
    ids=["null-origin", "null-destination", "null-year", "null-quarter"],
)
def test_load_t100_pins_nulls_that_raise(tmp_path, row, error, message):
    write_t100(tmp_path, [row])

    with pytest.raises(error, match=message):
        flights.build_t100_route_quarters(tmp_path)


# ------------------------------------------------------------------------------------- DB1B


def ticket(
    carrier,
    origin,
    destination,
    passengers=900.0,
    fare=900.0,
    distance=900.0,
    coupons=1,
    year=2021,
    quarter=1,
):
    return {
        "Year": year,
        "Quarter": quarter,
        "Origin": origin,
        "Dest": destination,
        "TkCarrier": carrier,
        "Passengers": passengers,
        "MktFare": fare,
        "MktDistance": distance,
        "MktCoupons": coupons,
    }


def filler_ticket(period):
    year, quarter = int(period[:4]), int(period[-1])
    return ticket("ZZ", "AAA", "BBB", 1.0, 10.0, 100.0, year=year, quarter=quarter)


def write_db1b(raw, extra_2021q1):
    periods = {period: [filler_ticket(period)] for period in expand("quarter", "2021Q1", "2025Q2")}
    periods["2021Q1"] += extra_2021q1
    periods["2020Q4"] = periods["2025Q3"] = [ticket("AA", "JFK", "LAX")]
    write_periods(raw / "db1b", DB1B_SCHEMA, periods)


def test_load_db1b_pins_rows(tmp_path):
    write_db1b(
        tmp_path,
        [
            ticket("AA", "JFK", "LAX", 2.0, 100.0, 2475.0),
            # The reverse direction joins the same route; the fare is passenger-weighted.
            ticket("AA", "LAX", "JFK", 3.0, 200.0, 2475.0),
            ticket(" aa ", " jfk ", "LAX ", 1.0, 50.0, 2400.0),
            ticket("  ", "ORD", "", 1.0, 70.0, 500.0),
            ticket("DL", "ATL", "MCO", None, 100.0, 404.0),
            # A null fare counts as zero revenue for passengers who are still counted.
            ticket("UA", "ORD", "DEN", 1.0, None, 900.0),
            ticket("UA", "ORD", "DEN", 1.0, 300.0, None),
            ticket("WN", "HOU", "MDW", 0.0, 80.0, None),
            ticket("B6", "BOS", "JFK", 4.0, 60.0, 187.0, year=2019),
            # Dropped: not exactly one coupon, no carrier, or neither airport.
            ticket("AA", "JFK", "LAX", coupons=2),
            ticket("AA", "JFK", "LAX", coupons=0),
            ticket("AA", "JFK", "LAX", coupons=None),
            ticket(None, "JFK", "LAX"),
            ticket("AA", None, None),
        ],
    )

    frame = flights.build_db1b_route_quarters(tmp_path)

    dtypes = {
        "route": "object",
        "airport_1": "object",
        "airport_2": "object",
        "year": "int64",
        "quarter": "int64",
        "carrier": "object",
        "db1b_passengers": "float64",
        "db1b_distance": "float64",
        "avg_fare": "object",
    }
    nan = float("nan")
    filler = ("AAA-BBB", "AAA", "BBB")
    later = [
        (year, quarter)
        for year in range(2021, 2026)
        for quarter in range(1, 5)
        if (2021, 1) < (year, quarter) <= (2025, 2)
    ]
    assert_pinned(
        frame,
        expect(
            dtypes,
            [
                (" jfk -LAX ", " jfk ", "LAX ", 2021, 1, " aa ", 1, 2400, 50.0),
                ("-ORD", "", "ORD", 2021, 1, "  ", 1, 500, 70.0),
                (*filler, 2021, 1, "ZZ", 1, 100, 10.0),
                ("ATL-MCO", "ATL", "MCO", 2021, 1, "DL", 0, 404, pd.NA),
                ("BOS-JFK", "BOS", "JFK", 2019, 1, "B6", 4, 187, 60.0),
                ("DEN-ORD", "DEN", "ORD", 2021, 1, "UA", 2, 900, 150.0),
                ("HOU-MDW", "HOU", "MDW", 2021, 1, "WN", 0, nan, pd.NA),
                ("JFK-LAX", "JFK", "LAX", 2021, 1, "AA", 5, 2475, 160.0),
                *[(*filler, year, quarter, "ZZ", 1, 100, 10.0) for year, quarter in later],
            ],
        ),
    )


@pytest.mark.parametrize(
    ("row", "error", "message"),
    [
        (ticket("AA", None, "LAX"), TypeError, "not supported between"),
        (ticket("AA", "JFK", None), TypeError, "not supported between"),
        (ticket("AA", "JFK", "LAX", year=None), ValueError, "non-finite"),
        (ticket("AA", "JFK", "LAX", quarter=None), ValueError, "non-finite"),
    ],
    ids=["null-origin", "null-destination", "null-year", "null-quarter"],
)
def test_load_db1b_pins_nulls_that_raise(tmp_path, row, error, message):
    write_db1b(tmp_path, [row])

    with pytest.raises(error, match=message):
        flights.build_db1b_route_quarters(tmp_path)


# ---------------------------------------------------------------------------------- On-time


def flight(marketing, operating, origin, destination, cancelled=0.0, year=2021, month=1):
    return {
        "Year": year,
        "Month": month,
        "Marketing_Airline_Network": marketing,
        "Operating_Airline": operating,
        "Origin": origin,
        "Dest": destination,
        "Cancelled": cancelled,
    }


def filler_flight(period):
    year, month = map(int, period.split("-"))
    return flight("ZZ", "ZZ", "AAA", "BBB", year=year, month=month)


def write_on_time(raw, extra_january, extra_february=()):
    periods = {period: [filler_flight(period)] for period in expand("month", "2021-01", "2025-12")}
    periods["2021-01"] += extra_january
    periods["2021-02"] += extra_february
    periods["2020-12"] = [flight("AA", "MQ", "JFK", "LAX")]
    write_periods(raw / "on_time", MARKETING_SCHEMA, periods)


@pytest.fixture
def on_time_raw(tmp_path):
    write_on_time(
        tmp_path,
        [
            flight("AA", "MQ", "JFK", "LAX"),
            flight("AA", "MQ", "LAX", "JFK", cancelled=1.0),
            flight("AA", "AA", "JFK", "LAX"),
            flight("UA", "MQ", "JFK", "LAX"),
            # An operator with no performed flight is shared out by scheduled flights.
            *[flight("DL", "OO", "ATL", "MCO", cancelled=1.0) for _ in range(3)],
            flight("AS", "OO", "ATL", "MCO", cancelled=1.0),
            # A null cancellation flag is neither performed nor cancelled.
            flight("B6", "B6", "BOS", "ORD", cancelled=None),
            flight(" aa ", " mq ", " jfk ", "lax "),
            flight("", "  ", "", "MIA"),
            flight("NK", "NK", "JFK", "LAX", year=2019),
            # Dropped: no marketing carrier, no operating carrier, or neither airport.
            flight(None, "MQ", "JFK", "LAX"),
            flight("AA", None, "JFK", "LAX"),
            flight("AA", "MQ", None, None),
        ],
        [flight("AA", "MQ", "JFK", "LAX", month=2)],
    )
    return tmp_path


MARKETING_DTYPES = {
    "route": "object",
    "airport_1": "object",
    "airport_2": "object",
    "year": "int64",
    "quarter": "int8",
    "carrier": "object",
    "scheduled_flights": "int64",
    "performed_flights": "int8",
    "cancellations": "float64",
}
CROSSWALK_DTYPES = {
    "route": "object",
    "airport_1": "object",
    "airport_2": "object",
    "year": "int64",
    "quarter": "int8",
    "operating_carrier": "object",
    "marketing_carrier": "object",
    "attribution_share": "float64",
}
QUARTERS = [(year, quarter) for year in range(2021, 2026) for quarter in range(1, 5)]


def expected_marketing():
    # Three filler months per quarter: a month that is not read leaves fewer than three.
    filler = [("AAA-BBB", "AAA", "BBB", *when, "ZZ", 3, 3, 0) for when in QUARTERS]
    return expect(
        MARKETING_DTYPES,
        [
            (" jfk -lax ", " jfk ", "lax ", 2021, 1, " aa ", 1, 1, 0),
            ("-MIA", "", "MIA", 2021, 1, "", 1, 1, 0),
            *filler,
            ("ATL-MCO", "ATL", "MCO", 2021, 1, "AS", 1, 0, 1),
            ("ATL-MCO", "ATL", "MCO", 2021, 1, "DL", 3, 0, 3),
            ("BOS-ORD", "BOS", "ORD", 2021, 1, "B6", 1, 0, 0),
            ("JFK-LAX", "JFK", "LAX", 2019, 1, "NK", 1, 1, 0),
            ("JFK-LAX", "JFK", "LAX", 2021, 1, "AA", 4, 3, 1),
            ("JFK-LAX", "JFK", "LAX", 2021, 1, "UA", 1, 1, 0),
        ],
    )


def test_load_ontime_pins_rows(on_time_raw):
    frame = flights.build_ontime_route_quarters(on_time_raw)

    assert_pinned(frame, expected_marketing())


def test_load_ontime_pins_rows_and_carrier_crosswalk(on_time_raw):
    frame, crosswalk = flights.build_ontime_route_quarters(on_time_raw, return_crosswalk=True)

    assert_pinned(frame, expected_marketing())
    filler = [("AAA-BBB", "AAA", "BBB", *when, "ZZ", "ZZ", 1.0) for when in QUARTERS]
    assert_pinned(
        crosswalk,
        expect(
            CROSSWALK_DTYPES,
            [
                (" jfk -lax ", " jfk ", "lax ", 2021, 1, " mq ", " aa ", 1.0),
                ("-MIA", "", "MIA", 2021, 1, "  ", "", 1.0),
                *filler,
                ("ATL-MCO", "ATL", "MCO", 2021, 1, "OO", "AS", 0.25),
                ("ATL-MCO", "ATL", "MCO", 2021, 1, "OO", "DL", 0.75),
                ("BOS-ORD", "BOS", "ORD", 2021, 1, "B6", "B6", 1.0),
                ("JFK-LAX", "JFK", "LAX", 2019, 1, "NK", "NK", 1.0),
                ("JFK-LAX", "JFK", "LAX", 2021, 1, "AA", "AA", 1.0),
                ("JFK-LAX", "JFK", "LAX", 2021, 1, "MQ", "AA", 2 / 3),
                ("JFK-LAX", "JFK", "LAX", 2021, 1, "MQ", "UA", 1 / 3),
            ],
        ),
    )


@pytest.mark.parametrize(
    ("row", "error", "message"),
    [
        (flight("AA", "MQ", None, "LAX"), TypeError, "not supported between"),
        (flight("AA", "MQ", "JFK", None), TypeError, "not supported between"),
        (flight("AA", "MQ", "JFK", "LAX", year=None), ValueError, "non-finite"),
        (flight("AA", "MQ", "JFK", "LAX", month=None), ValueError, "non-finite"),
    ],
    ids=["null-origin", "null-destination", "null-year", "null-month"],
)
def test_load_ontime_pins_nulls_that_raise(tmp_path, row, error, message):
    write_on_time(tmp_path, [row])

    with pytest.raises(error, match=message):
        flights.build_ontime_route_quarters(tmp_path)
