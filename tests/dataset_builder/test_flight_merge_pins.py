"""Pin the merged route-quarter table flight_pipeline returns.

Loader row filters are pinned in test_builder_loader_pins.py, whose helpers also add one ``ZZ``
AAA-BBB filler per period: on-time in every month of 2021-2025, T-100 in each first quarter,
DB1B through 2025Q2. These fixtures cover what happens after the filters: the combining of rows
and months, the carrier crosswalk, the T-100 attribution and its method flag, the three joins
and the DB1B coverage flag.

Some pinned results are quirks, such as a carrier with no departures being labelled ``direct``.
"""

import pandas as pd
from test_builder_loader_pins import (
    assert_pinned,
    expect,
    flight,
    segment,
    ticket,
    write_db1b,
    write_on_time,
    write_t100,
)

from airline_research.dataset_builder.flights_pipeline import flight_pipeline

NAN = float("nan")
NA = pd.NA

DTYPES = {
    "route": "object",
    "airport_1": "object",
    "airport_2": "object",
    "year": "int64",
    "quarter": "int8",
    "carrier": "object",
    "scheduled_flights": "int64",
    "performed_flights": "int8",
    "cancellations": "float64",
    "departures": "float64",
    "scheduled_departures": "float64",
    "seats": "float64",
    "t100_passengers": "float64",
    "t100_direct_departures": "float64",
    "t100_crosswalk_departures": "float64",
    "t100_unmapped_departures": "float64",
    "t100_source_rows": "float64",
    "t100_distance": "object",
    "payload": "object",
    "t100_attribution_method": "object",
    "t100_matched": "int8",
    "db1b_passengers": "float64",
    "db1b_distance": "float64",
    "avg_fare": "object",
    "db1b_matched": "int8",
    "db1b_in_coverage": "int8",
}

QUARTERS = [(year, quarter) for year in range(2021, 2026) for quarter in range(1, 5)]
# Departures, scheduled, seats, passengers; direct, crosswalk, unmapped departures; source rows,
# distance, payload, method.
FILLER_T100 = (1, 2, 3, 4, 1, 0, 0, 1, 5, 6, "direct")
FILLER_DB1B = (1, 100, 10)


def row(route, year, quarter, carrier, flights, t100=None, db1b=None, covered=1):
    """One expected row; ``t100`` or ``db1b`` left out means that join found nothing."""
    return (
        route,
        *route.split("-"),
        year,
        quarter,
        carrier,
        *flights,
        *(t100 or (NAN,) * 11),
        int(t100 is not None),
        *(db1b or (NAN,) * 3),
        int(db1b is not None),
        covered,
    )


def filler_rows():
    return [
        row(
            "AAA-BBB",
            year,
            quarter,
            "ZZ",
            (3, 3, 0),
            t100=FILLER_T100 if quarter == 1 else None,
            db1b=FILLER_DB1B if (year, quarter) <= (2025, 2) else None,
            covered=int((year, quarter) <= (2025, 2)),
        )
        for year, quarter in QUARTERS
    ]


def flown(marketing, operating, origin, destination, performed=1, cancelled=0, month=1):
    return [
        flight(marketing, operating, origin, destination, cancelled=flag, month=month)
        for flag in (0.0,) * performed + (1.0,) * cancelled
    ]


def test_flight_pipeline_pins_merged_route_quarters(tmp_path):
    write_on_time(
        tmp_path,
        [
            # Past DB1B coverage, although the quarter number is within it.
            flight("ZZ", "ZZ", "AAA", "BBB", year=2026),
            # DFW-ORD: AA flies itself and through MQ and OO. MQ also flies for UA, so MQ's
            # traffic splits 3:1 on performed flights (it would be 1:1 on scheduled ones).
            *flown("AA", "AA", "DFW", "ORD", performed=2),
            *flown("AA", "MQ", "DFW", "ORD", performed=2),
            *flown("AA", "OO", "DFW", "ORD"),
            *flown("UA", "MQ", "DFW", "ORD"),
            # BOS-MIA
            *flown("AS", "AS", "BOS", "MIA"),
            *flown("AS", "QX", "BOS", "MIA"),
            *flown("B6", "B6", "BOS", "MIA"),
            *flown("DL", "DL", "BOS", "MIA"),
            *flown("DL", "OO", "BOS", "MIA"),
            *flown("HA", "HA", "BOS", "MIA"),
            *flown("NK", "YX", "BOS", "MIA"),
            *flown("WN", "ZW", "BOS", "MIA"),
            # DEN-SLC: XE performed nothing for US, so US gets none of XE's traffic.
            *flown("CO", "XE", "DEN", "SLC"),
            *flown("US", "XE", "DEN", "SLC", performed=0, cancelled=1),
            # IAH-MSY: EV performed nothing at all, so its traffic splits on scheduled flights.
            *flown("CO", "EV", "IAH", "MSY", performed=0, cancelled=3),
            *flown("US", "EV", "IAH", "MSY", performed=0, cancelled=1),
        ],
        [
            *flown("AA", "MQ", "DFW", "ORD", cancelled=1, month=2),
            *flown("UA", "MQ", "DFW", "ORD", performed=0, cancelled=2, month=2),
        ],
    )
    write_t100(
        tmp_path,
        [
            # measures: departures, scheduled departures, seats, passengers, distance, payload
            segment("AA", "DFW", "ORD", 10.0, 11.0, 1000.0, 800.0, 800.0, 100.0),
            segment("MQ", "DFW", "ORD", 80.0, 84.0, 8000.0, 6000.0, 900.0, 200.0),
            # No departures, so scheduled departures weight the distance and payload.
            segment("OO", "DFW", "ORD", 0.0, 30.0, 3000.0, 0.0, 1100.0, 500.0),
            # UA is no on-time operator here: unmapped, and it outranks UA's crosswalk share.
            segment("UA", "DFW", "ORD", 5.0, 6.0, 500.0, 400.0, 400.0, 40.0),
            # No on-time G4 flight: the row must not reach the result.
            segment("G4", "DFW", "ORD", 900.0, 900.0, 900.0, 900.0, 900.0, 900.0),
            segment("AS", "BOS", "MIA", 8.0, 9.0, 800.0, 700.0, 1200.0, 50.0),
            segment("QX", "BOS", "MIA", 0.0, 0.0, 0.0, 0.0, 1500.0, 70.0),
            # Three segments of one operator: distance and payload take the plain mean.
            segment("B6", "BOS", "MIA", 1.0, 2.0, 100.0, 50.0, 100.0, 10.0),
            segment("B6", "BOS", "MIA", 2.0, 3.0, 200.0, 60.0, 200.0, 20.0),
            segment("B6", "BOS", "MIA", 7.0, 8.0, 700.0, 90.0, 600.0, 60.0),
            # DL's own segment has no departures, so DL is not "mixed".
            segment("DL", "BOS", "MIA", 0.0, 2.0, 100.0, 0.0, 1300.0, 90.0),
            segment("OO", "BOS", "MIA", 4.0, 4.0, 200.0, 150.0, 1000.0, 60.0),
            # Nothing to weight by: distance and payload are missing.
            segment("HA", "BOS", "MIA", 0.0, 0.0, 0.0, 0.0, 2500.0, 0.0),
            # NK's unmapped segment has no departures, so NK is not "unmapped_operator".
            segment("NK", "BOS", "MIA", 0.0, 3.0, 300.0, 0.0, 1300.0, 70.0),
            segment("YX", "BOS", "MIA", 6.0, 6.0, 600.0, 500.0, 1000.0, 40.0),
            segment("WN", "BOS", "MIA", 7.0, 7.0, 700.0, 600.0, 1100.0, 45.0),
            segment("XE", "DEN", "SLC", 10.0, 12.0, 1000.0, 900.0, 390.0, 30.0),
            segment("EV", "IAH", "MSY", 0.0, 8.0, 400.0, 0.0, 300.0, 20.0),
        ],
    )
    write_db1b(
        tmp_path,
        [
            # passengers, fare, distance: weighted fare 330, mean distance 300.
            ticket("AA", "DFW", "ORD", 1.0, 100.0, 100.0),
            ticket("AA", "DFW", "ORD", 2.0, 200.0, 200.0),
            ticket("AA", "DFW", "ORD", 7.0, 400.0, 600.0),
            # No on-time F9 flight: the row must not reach the result.
            ticket("F9", "DFW", "ORD"),
            # No passengers: matched, with no fare.
            ticket("HA", "BOS", "MIA", 0.0, 120.0, 2600.0),
        ],
    )

    frame = flight_pipeline(tmp_path)

    filler = filler_rows()
    past_coverage = row("AAA-BBB", 2026, 1, "ZZ", (1, 1, 0), covered=0)
    bos = ("BOS-MIA", 2021, 1)
    den = ("DEN-SLC", 2021, 1)
    dfw = ("DFW-ORD", 2021, 1)
    iah = ("IAH-MSY", 2021, 1)
    assert_pinned(
        frame,
        expect(
            DTYPES,
            [
                *filler,
                past_coverage,
                row(*bos, "AS", (2, 2, 0), (8, 9, 800, 700, 8, 0, 0, 2, 1200, 50, "direct")),
                row(*bos, "B6", (1, 1, 0), (10, 13, 1000, 200, 10, 0, 0, 1, 300, 30, "direct")),
                row(
                    *bos,
                    "DL",
                    (2, 2, 0),
                    (4, 6, 300, 150, 0, 4, 0, 2, 1100, 70, "operator_crosswalk"),
                ),
                row(
                    *bos,
                    "HA",
                    (1, 1, 0),
                    (0, 0, 0, 0, 0, 0, 0, 1, NA, NA, "direct"),
                    (0, 2600, NA),
                ),
                row(
                    *bos,
                    "NK",
                    (1, 1, 0),
                    (6, 9, 900, 500, 0, 6, 0, 2, 1100, 50, "operator_crosswalk"),
                ),
                row(
                    *bos,
                    "WN",
                    (1, 1, 0),
                    (7, 7, 700, 600, 0, 0, 7, 1, 1100, 45, "unmapped_operator"),
                ),
                row(
                    *den,
                    "CO",
                    (1, 1, 0),
                    (10, 12, 1000, 900, 0, 10, 0, 1, 390, 30, "operator_crosswalk"),
                ),
                row(*den, "US", (1, 0, 1), (0, 0, 0, 0, 0, 0, 0, 1, NA, NA, "direct")),
                # Distance 950 and payload 280: weights 10 (AA), 60 (MQ share), 30 (OO scheduled).
                row(
                    *dfw,
                    "AA",
                    (7, 6, 1),
                    (70, 104, 10000, 5300, 10, 60, 0, 3, 950, 280, "mixed"),
                    (10, 300, 330),
                ),
                row(
                    *dfw,
                    "UA",
                    (3, 1, 2),
                    (25, 27, 2500, 1900, 0, 20, 5, 2, 800, 168, "unmapped_operator"),
                ),
                row(*iah, "CO", (3, 0, 3), (0, 6, 300, 0, 0, 0, 0, 1, 300, 20, "direct")),
                row(*iah, "US", (1, 0, 1), (0, 2, 100, 0, 0, 0, 0, 1, 300, 20, "direct")),
            ],
        ),
    )


def test_flight_pipeline_pins_dtypes_without_zero_denominators(tmp_path):
    """With no zero weight or zero passengers, the three ratio columns stay numeric."""
    write_on_time(tmp_path, [])
    write_t100(tmp_path, [])
    write_db1b(tmp_path, [])

    frame = flight_pipeline(tmp_path)

    numeric = dict.fromkeys(("t100_distance", "payload", "avg_fare"), "float64")
    assert_pinned(frame, expect(DTYPES | numeric, filler_rows()))
