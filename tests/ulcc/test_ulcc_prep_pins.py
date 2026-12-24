"""Pin the exact frames ulcc's T-100 and DB1B aggregate loaders return, row filters included.

Fixtures are typed Parquet written through the real ingestion schemas and manifest, with messy
values (null, blank, padded, lowercase) and a row for each filter to drop. Dropped rows carry
loud values, so a filter that stops applying changes a pinned frame or row count. Columns the
loaders pass over hold values of their own, so reading one of them instead shows too. Some
pinned results are quirks, such as a blank airport surviving as ``""``; they are current
behaviour.
"""

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.ulcc import data as ulcc_data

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


def quarter(value):
    return pd.Period(value, freq="Q")


Q2, Q3, Q1_22 = quarter("2021Q2"), quarter("2021Q3"), quarter("2022Q1")

MARKET_DTYPES = {"market": "string", "airport_1": "string", "airport_2": "string"}
MIA = ("-MIA", "", "MIA")
ATL_ORD = ("ATL-ORD", "ATL", "ORD")
AUS_DFW = ("AUS-DFW", "AUS", "DFW")
BOS_JFK = ("BOS-JFK", "BOS", "JFK")
SEA_SEA = ("SEA-SEA", "SEA", "SEA")


# ------------------------------------------------------------------------------------- T-100


def segment(origin, destination, carrier, departures, seats, passengers, distance, **changes):
    row = {
        "YEAR": 2021,
        "QUARTER": 2,
        "ORIGIN": origin,
        "DEST": destination,
        "UNIQUE_CARRIER": carrier,
        "CARRIER": "XX",
        "DEPARTURES_PERFORMED": departures,
        "DEPARTURES_SCHEDULED": 7777.0,
        "SEATS": seats,
        "PASSENGERS": passengers,
        "DISTANCE": distance,
    }
    return row | changes


def loud_segment(origin="ORD", destination="ATL", carrier="AA", **changes):
    return segment(origin, destination, carrier, 9000.0, 9000.0, 9000.0, 9000.0, **changes)


T100_2021 = [
    # One row per way of being active (departures, seats or passengers alone), and one inactive.
    segment("DFW", "AUS", "WN", 2.0, None, None, 190.0),
    segment("DFW", "AUS", "DL", None, 500.0, None, None),
    segment("DFW", "AUS", "UA", None, None, 7.0, 190.0),
    segment("DFW", "AUS", "F9", None, 0.0, None, 190.0),
    segment("ORD", "ATL", "AA", 10.0, 1000.0, 800.0, 100.0),
    segment(" atl ", "ord ", " aa ", 5.0, 500.0, 400.0, 200.0),
    # A skewed third distance, so a mean differs from a median.
    segment("ORD", "ATL", "AA", 0.0, 0.0, 0.0, 600.0),
    segment("ATL", "ORD", "AA", 4.0, 400.0, 300.0, 600.0, QUARTER=3),
    segment("bos", "jfk", " b6 ", 7.0, 70.0, 60.0, 187.0),
    # Blank (not null) carrier and airport are kept as "".
    segment("ORD", "ATL", "  ", 8.0, 800.0, 700.0, 600.0),
    segment("  ", "mia", "AA", 6.0, 60.0, 50.0, 1000.0),
    # No filter removes a market from an airport to itself.
    segment("SEA", " sea ", "AS", 1.0, 10.0, 9.0, 0.0),
    # Each row below is dropped by one filter.
    loud_segment(QUARTER=1),
    loud_segment(origin=None),
    loud_segment(destination=None),
    loud_segment(carrier=None),
]
T100_2022 = [
    segment("ORD", "ATL", "AA", 6.0, 600.0, 500.0, 600.0, YEAR=2022, QUARTER=1),
    loud_segment(YEAR=2022, QUARTER=2),
]
# Share a group with three rows of the first folder. Distance is the mean of the three per-file
# means (300, 600, 600), which differs from their median and from the mean of the five rows.
T100_OTHER_FOLDER = [segment("ORD", "ATL", "AA", 1.0, 100.0, 90.0, 600.0)]
T100_THIRD_FOLDER = [segment("ORD", "ATL", "AA", 2.0, 200.0, 150.0, 600.0)]


def test_t100_loader_pins_the_quarterly_aggregate(tmp_path):
    first = write_periods(
        tmp_path / "t100",
        T100_SCHEMA,
        # The 2020 and 2023 files are outside the range; their rows are dated inside it.
        {
            "2020": [loud_segment()],
            "2021": T100_2021,
            "2022": T100_2022,
            "2023": [loud_segment()],
        },
    )
    second = write_periods(tmp_path / "t100_other", T100_SCHEMA, {"2021": T100_OTHER_FOLDER})
    third = write_periods(tmp_path / "t100_third", T100_SCHEMA, {"2021": T100_THIRD_FOLDER})

    result, rows_read = ulcc_data.load_t100_aggregated(
        [str(first), str(second), str(third)], "2021Q2", "2022Q1"
    )

    dtypes = MARKET_DTYPES | {
        "carrier": "string",
        "quarter": "period[Q-DEC]",
        "departures": "float64",
        "seats": "float64",
        "passengers": "float64",
        "distance": "float64",
        "arr_delay_total": "float64",
        "cancellations": "float64",
        "active": "bool",
    }
    # T-100 has no delay or cancellation columns, so both totals are zero.
    # fmt: off
    expected = [
        (*MIA, "AA", Q2, 6.0, 60.0, 50.0, 1000.0, 0.0, 0.0, True),
        (*ATL_ORD, "", Q2, 8.0, 800.0, 700.0, 600.0, 0.0, 0.0, True),
        (*ATL_ORD, "AA", Q2, 18.0, 1800.0, 1440.0, 500.0, 0.0, 0.0, True),
        (*ATL_ORD, "AA", Q3, 4.0, 400.0, 300.0, 600.0, 0.0, 0.0, True),
        (*ATL_ORD, "AA", Q1_22, 6.0, 600.0, 500.0, 600.0, 0.0, 0.0, True),
        (*AUS_DFW, "DL", Q2, 0.0, 500.0, 0.0, NAN, 0.0, 0.0, True),
        (*AUS_DFW, "F9", Q2, 0.0, 0.0, 0.0, 190.0, 0.0, 0.0, False),
        (*AUS_DFW, "UA", Q2, 0.0, 0.0, 7.0, 190.0, 0.0, 0.0, True),
        (*AUS_DFW, "WN", Q2, 2.0, 0.0, 0.0, 190.0, 0.0, 0.0, True),
        (*BOS_JFK, "B6", Q2, 7.0, 70.0, 60.0, 187.0, 0.0, 0.0, True),
        (*SEA_SEA, "AS", Q2, 1.0, 10.0, 9.0, 0.0, 0.0, 0.0, True),
    ]
    # fmt: on
    assert_pinned(result, expect(dtypes, expected))
    # Twelve kept rows in 2021, one in 2022 and one in each of the other two folders.
    assert rows_read == 15


# -------------------------------------------------------------------------------------- DB1B


def fare(origin, destination, mkt_fare, passengers, miles, **changes):
    row = {
        "Year": 2021,
        "Quarter": 2,
        "Origin": origin,
        "Dest": destination,
        "TkCarrier": "AA",
        "RPCarrier": "MQ",
        "OpCarrier": "OO",
        "MktFare": mkt_fare,
        "Passengers": passengers,
        "MktMilesFlown": miles,
        "MktDistance": 7777.0,
        "NonStopMiles": 8888.0,
    }
    return row | changes


def loud_fare(origin="ORD", destination="ATL", **changes):
    return fare(origin, destination, 400.0, 9000.0, 9000.0, **changes)


DB1B_Q2 = [
    fare("ORD", "ATL", 100.0, 1.0, 600.0),
    fare(" atl ", "ord ", 200.0, 3.0, 700.0, TkCarrier=" aa "),
    # A null passenger count weighs as one; a null distance leaves the distance mean alone.
    fare("ATL", "ORD", 300.0, None, None),
    # Fares on both bounds are kept; a market with no distance at all has a NaN one.
    fare("DFW", "AUS", 50.0, 2.0, None),
    fare("DFW", "AUS", 500.0, 2.0, None),
    # Blank (not null) airport is kept as ""; a null or blank carrier drops nothing.
    fare("  ", "mia", 80.0, 4.0, 100.0, TkCarrier="  "),
    fare("bos", "jfk", 120.0, 2.0, 187.0, TkCarrier=None),
    fare("SEA", " sea ", 60.0, 1.0, 10.0),
    # Each row below is dropped by one filter; these four still count as rows read.
    fare("ORD", "ATL", 49.99, 9000.0, 9000.0),
    fare("DFW", "AUS", 500.01, 9000.0, 9000.0),
    fare("ORD", "ATL", 400.0, 0.0, 9000.0),
    fare("DFW", "AUS", 400.0, -5.0, 9000.0),
    # These are dropped before rows are counted.
    loud_fare(Quarter=1),
    loud_fare(origin=None),
    loud_fare(destination=None),
    fare("ORD", "ATL", None, 9000.0, 9000.0),
]
DB1B_Q3 = [fare("ORD", "ATL", 150.0, 2.0, 606.0, Quarter=3), loud_fare(Quarter=4)]
DB1B_OTHER_FOLDER = {
    # Shares a group with the first folder. The files carry different passenger counts, so the
    # pooled average fare (360) differs from the mean of the per-file averages (200 and 400).
    "2021Q2": [fare("ORD", "ATL", 400.0, 20.0, 900.0)],
    # Every row of this file fails a fare filter, so it adds rows read but no aggregate.
    "2021Q3": [fare("ORD", "ATL", 9000.0, 1.0, 9000.0, Quarter=3)],
}


def test_db1b_loader_pins_the_quarterly_aggregate(tmp_path):
    first = write_periods(
        tmp_path / "db1b",
        DB1B_SCHEMA,
        # The Q1 and Q4 files are outside the range; their rows are dated inside it.
        {"2021Q1": [loud_fare()], "2021Q2": DB1B_Q2, "2021Q3": DB1B_Q3, "2021Q4": [loud_fare()]},
    )
    second = write_periods(tmp_path / "db1b_other", DB1B_SCHEMA, DB1B_OTHER_FOLDER)

    result, rows_read = ulcc_data.load_db1b_aggregated(
        [str(first), str(second)], "2021Q2", "2021Q3", 50.0, 500.0
    )

    dtypes = MARKET_DTYPES | {
        "quarter": "period[Q-DEC]",
        "sampled_passengers": "float64",
        "db1b_records": "int64",
        "average_fare": "float64",
        "log_average_fare": "float64",
        "db1b_distance": "float64",
    }

    def row(market, when, passengers, records, average, distance):
        return (*market, when, passengers, records, average, np.log(average), distance)

    expected = [
        row(MIA, Q2, 4.0, 1, 80.0, 100.0),
        row(ATL_ORD, Q2, 25.0, 4, 360.0, 862.5),
        row(ATL_ORD, Q3, 2.0, 1, 150.0, 606.0),
        row(AUS_DFW, Q2, 4.0, 2, 275.0, NAN),
        row(BOS_JFK, Q2, 2.0, 1, 120.0, 187.0),
        row(SEA_SEA, Q2, 1.0, 1, 60.0, 10.0),
    ]
    assert_pinned(result, expect(dtypes, expected))
    # Twelve rows of the first Q2 file, one of its Q3 file and two of the second folder.
    assert rows_read == 15


# -------------------------------------------------------------------------- null year or quarter


@pytest.mark.parametrize("column", ["YEAR", "QUARTER"])
def test_t100_loader_raises_on_a_null_period_part(tmp_path, column):
    rows = [loud_segment(), loud_segment(**{column: None})]
    folder = write_periods(tmp_path / "t100", T100_SCHEMA, {"2021": rows})

    with pytest.raises(ValueError, match="<NA>"):
        ulcc_data.load_t100_aggregated([str(folder)], "2021Q1", "2021Q4")


@pytest.mark.parametrize("column", ["Year", "Quarter"])
def test_db1b_loader_raises_on_a_null_period_part(tmp_path, column):
    rows = [loud_fare(), loud_fare(**{column: None})]
    folder = write_periods(tmp_path / "db1b", DB1B_SCHEMA, {"2021Q2": rows})

    with pytest.raises(ValueError, match="<NA>"):
        ulcc_data.load_db1b_aggregated([str(folder)], "2021Q1", "2021Q4", 0, 1000)
