"""Pin the carrier-year raw metrics build_raw_metrics returns from all of its inputs.

Loader row filters are pinned in test_loader_pins.py. These fixtures cover what happens after
them: the combining of rows, quarters, months and folders, the joins, the thresholds, and the
year and carrier selections. Dropped rows carry loud values.

AA 2021 is complete in every source. DL 2021 falls below each source's threshold. AA 2022 is in
T-100 only. DL 2022 sits exactly at the default departure minimum and has a zero employee total.
B6 2022 is in P-1.2 only, so the join onto the T-100 carrier-years has to drop it.
"""

import pytest
from test_loader_pins import (
    NAN,
    aircraft,
    assert_pinned,
    expect,
    filing,
    flight,
    segment,
    staff,
    ticket,
    write_periods,
)

from airline_research.business_model.data import build_raw_metrics
from airline_research.ingestion.b43 import B43_SCHEMA
from airline_research.ingestion.custom import ingest_custom
from airline_research.ingestion.custom.schema import CBD_SCHEMA
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.on_time import MARKETING_SCHEMA
from airline_research.ingestion.p6 import P6_SCHEMA
from airline_research.ingestion.p10 import P10_SCHEMA
from airline_research.ingestion.p12 import P12_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA

# ------------------------------------------------------------------------------------ T-100

T100_NAMES = {"AA": "AA Inc.", "DL": "Delta", "B6": "JetBlue", "UA": "United"}


def leg(carrier, origin, destination, departures, miles=100.0, passengers=None, year=2021):
    """A T-100 segment with ten seats and six air minutes per departure."""
    changes = {"YEAR": year, "DISTANCE": miles, "UNIQUE_CARRIER_NAME": T100_NAMES[carrier]}
    if passengers is not None:
        changes["PASSENGERS"] = passengers
    return segment(carrier, origin, destination, departures, **changes)


def outside_t100(year):
    return [leg("AA", "ZZZ", "ORD", 9000.0, year=year)]


T100_FIRST = {
    "2020": outside_t100(2020),
    "2021": [
        leg("AA", "ATL", "ORD", 300.0, 100.0, 2100.0),
        leg("AA", "ATL", "DFW", 100.0, 700.0, 900.0),
        leg("AA", "BOS", "ORD", 250.0, 900.0, 2000.0),
        leg("AA", "CLT", "ORD", 200.0, 500.0, 1000.0),
        leg("DL", "ATL", "LAX", 300.0),
        leg("DL", "BOS", "LAX", 400.0),
        leg("DL", "CLT", "LAX", 300.0),
        leg("DL", "DTW", "LAX", 200.0),
        leg("DL", "MSP", "LAX", 100.0),
        leg("B6", "JFK", "BOS", 999.0),  # one departure short of the default minimum
        leg("UA", "ORD", "DEN", 5000.0),  # not a selected carrier
    ],
    "2022": [
        leg("AA", "ORD", "ATL", 700.0, 200.0, 5000.0, year=2022),
        leg("DL", "LAX", "JFK", 600.0, 300.0, year=2022),
    ],
}
T100_SECOND = {
    "2021": [
        leg("AA", "ATL", "ORD", 50.0, 100.0, 500.0),
        leg("AA", "DEN", "ORD", 150.0, 900.0, 1200.0),
        leg("AA", "EWR", "ORD", 100.0, 700.0, 600.0),
        leg("AA", "FLL", "ORD", 50.0, 1000.0, 200.0),  # sixth-busiest origin
        leg("DL", "ATL", "LAX", 200.0),
    ],
    "2022": [
        leg("AA", "ATL", "ORD", 500.0, 400.0, 3000.0, year=2022),
        leg("DL", "LAX", "JFK", 400.0, 300.0, year=2022),
    ],
    "2023": outside_t100(2023),
}


# ---------------------------------------------------------------------------------- Form 41


def p12(carrier, quarter, base, year=2021):
    money = {
        "OP_EXPENSES": 100.0 * base,
        "TRANS_REV_PAX": 50.0 * base,
        "OP_REVENUES": 120.0 * base,
        "PROP_BAG": 5.0 * base,
        "RES_CANCEL_FEES": 3.0 * base,
    }
    return filing(carrier, quarter, year=year, name="P12 name", **money)


def p6(carrier, quarter, base, year=2021):
    return filing(carrier, quarter, year=year, name="P6 name", SALARIES_BENEFITS=10.0 * base)


def outside_form41(row):
    """Selected-carrier rows in years outside the selection."""
    return {"2020": [row(2020)], "2023": [row(2023)]}


P12_FIRST = {
    **outside_form41(lambda year: p12("AA", 1, 900.0, year)),
    "2021": [
        p12("AA", 1, 1.0),
        p12("AA", 2, 2.0),
        p12("AA", 3, 3.0),
        p12("DL", 1, 1.0),
        p12("DL", 2, 1.0),
        p12("UA", 1, 900.0),
    ],
}
# AA and DL both repeat quarter 3, so a row count would differ from a quarter count.
P12_SECOND = {
    "2021": [p12("AA", 3, 4.0), p12("AA", 4, 10.0), p12("DL", 3, 1.0), p12("DL", 3, 1.0)],
    "2022": [p12("B6", 1, 900.0, 2022)],
}
P6_FIRST = {
    **outside_form41(lambda year: p6("AA", 1, 900.0, year)),
    "2021": [
        p6("AA", 1, 1.0),
        p6("AA", 2, 2.0),
        p6("AA", 3, 3.0),
        p6("DL", 1, 1.0),
        p6("DL", 2, 1.0),
        p6("UA", 1, 900.0),
    ],
    "2022": [p6("DL", 1, 1.0, 2022), p6("DL", 2, 1.0, 2022)],
}
P6_SECOND = {"2021": [p6("AA", 3, 4.0), p6("AA", 4, 10.0), p6("DL", 3, 1.0), p6("DL", 3, 1.0)]}
P10_FIRST = {
    **outside_form41(lambda year: staff("AA", 900, 900, 900, year=year)),
    "2021": [staff("AA", 10, 20, 100), staff("DL", 6, 4, 50), staff("UA", 900, 900, 900)],
    "2022": [staff("DL", 5, 5, 0, year=2022)],
}
P10_SECOND = {"2021": [staff("AA", 30, 50, 400)]}
# The repeated tail N1 counts once, with the model from the first folder.
B43_FIRST = {
    **outside_form41(lambda year: aircraft("AA", "Y1", "A320", year=year)),
    "2021": [
        aircraft("AA", "N1", "B737-800"),
        aircraft("AA", "N2", "B737-700"),
        aircraft("AA", "N3", "A321"),
        aircraft("DL", "D1", "E175"),
        aircraft("DL", "D2", "E190"),
        aircraft("DL", "D3", "CRJ900"),
        aircraft("UA", "U1", "A320"),
    ],
    "2022": [aircraft("DL", "L1", "B717", year=2022)],
}
B43_SECOND = {
    "2021": [
        aircraft("AA", "N1", "A321"),
        aircraft("AA", "N4", "B737-900"),
        aircraft("AA", "N5", "B757-200"),
    ]
}


# ---------------------------------------------------------------------------- DB1B, on-time

# AA 2021 pools to 13200 / 40 = 330; quarterly means, plain mean and median all differ.
DB1B_FIRST = {
    "2020Q4": [ticket("AA", 9000.0, year=2020, quarter=4)],
    "2021Q1": [ticket("AA", 100.0, 1.0), ticket("AA", 200.0, 3.0), ticket("DL", 100.0)],
    "2021Q2": [ticket("AA", 200.0, 10.0, quarter=2), ticket("DL", 200.0, quarter=2)],
    "2021Q3": [ticket("AA", 300.0, 5.0, quarter=3), ticket("DL", 600.0, 2.0, quarter=3)],
    "2022Q1": [ticket("DL", 150.0, 2.0, year=2022), ticket("UA", 9000.0, year=2022)],
    "2022Q2": [ticket("DL", 150.0, 2.0, year=2022, quarter=2)],
}
DB1B_SECOND = {
    "2021Q1": [ticket("AA", 500.0, 6.0)],
    "2021Q4": [ticket("AA", 400.0, 15.0, quarter=4)],
    "2022Q3": [ticket("DL", 150.0, 2.0, year=2022, quarter=3)],
    "2022Q4": [ticket("DL", 150.0, 2.0, year=2022, quarter=4)],
    "2023Q1": [ticket("AA", 9000.0, year=2023)],
}


def ontime_month(month):
    """One punctual AA flight; DL flies eleven months and is late in January only."""
    rows = [flight("AA", "AA", Month=month)]
    if month <= 11:
        late = float(month == 1)
        rows.append(flight("DL", "DL", late, late, Month=month))
    return rows


ONTIME_FIRST = {
    "2020-12": [flight("AA", "AA", 1.0, 1.0, Year=2020, Month=12)],
    **{f"2021-{month:02}": ontime_month(month) for month in range(1, 13)},
}
# Operated by AA and marketed by DL, so the carrier basis moves these four flights.
ONTIME_SECOND = {
    "2021-01": [
        *[flight("AA", "DL", 1.0, 0.0) for _ in range(3)],
        flight("AA", "DL", 0.0, 1.0),
        flight("UA", "UA", 1.0, 1.0),
    ],
    "2023-01": [flight("AA", "AA", 1.0, 1.0, Year=2023)],
}

# Mean of AA's top five is 10 and the median 5; DL has four of five.
CBD_ROWS = [
    ("AA", 2021, "ATL", 2),
    ("AA", 2021, "BOS", 3),
    ("AA", 2021, "CLT", 5),
    ("AA", 2021, "DEN", 10),
    ("AA", 2021, "EWR", 30),
    ("AA", 2021, "FLL", 9000),
    ("DL", 2021, "ATL", 1),
    ("DL", 2021, "BOS", 1),
    ("DL", 2021, "CLT", 1),
    ("DL", 2021, "DTW", 1),
]


@pytest.fixture
def t100_inputs(tmp_path):
    return [
        write_periods(tmp_path / "t100_first", T100_SCHEMA, T100_FIRST),
        write_periods(tmp_path / "t100_second", T100_SCHEMA, T100_SECOND),
    ]


@pytest.fixture
def every_input(tmp_path, t100_inputs):
    def pair(name, schema, first, second):
        return [
            write_periods(tmp_path / f"{name}_first", schema, first),
            write_periods(tmp_path / f"{name}_second", schema, second),
        ]

    lines = [",".join(CBD_SCHEMA.names)]
    lines += [f"{c},,{y},{a},1.0,10.0,{d},,,," for c, y, a, d in CBD_ROWS]
    custom = tmp_path / "custom"
    custom.mkdir()
    csv = custom / "airport_cbd_distances.csv"
    csv.write_text("\n".join(lines) + "\n")
    ingest_custom(csv, custom)
    return {
        "t100_inputs": t100_inputs,
        "db1b_inputs": pair("db1b", DB1B_SCHEMA, DB1B_FIRST, DB1B_SECOND),
        "ontime_inputs": pair("on_time", MARKETING_SCHEMA, ONTIME_FIRST, ONTIME_SECOND),
        "p12_inputs": pair("p12", P12_SCHEMA, P12_FIRST, P12_SECOND),
        "p6_inputs": pair("p6", P6_SCHEMA, P6_FIRST, P6_SECOND),
        "p10_inputs": pair("p10", P10_SCHEMA, P10_FIRST, P10_SECOND),
        "b43_inputs": pair("b43", B43_SCHEMA, B43_FIRST, B43_SECOND),
        "cbd_folder": custom,
    }


SELECTION = {"start_year": 2021, "end_year": 2022, "carriers": {" aa ", "dl", "B6"}}


# --------------------------------------------------------------------------------- expected

METRIC_DTYPES = {
    "carrier": "string",
    "carrier_name": "string",
    "year": "int64",
    **dict.fromkeys(
        [
            "unit_cost_per_asm_cents",
            "yield_per_rpm_cents",
            "operating_revenue_per_sector_usd",
            "average_fare_including_ancillary_usd",
            "network_density_departures_per_airport_day",
        ],
        "float64",
    ),
    "total_destinations": "int64",
    **dict.fromkeys(
        [
            "average_sector_miles",
            "average_top5_airport_cbd_distance_miles",
            "departure_punctuality_pct",
            "arrival_punctuality_pct",
            "load_factor_pct",
            "passengers_per_flight_crew_employee",
            "aircraft_hours_per_aircraft_day",
            "fleet_uniformity_pct",
            "aircraft_sectors_per_aircraft_day",
            "passengers_per_employee",
            "employees_per_aircraft",
            "personnel_cost_per_asm_cents",
            "flight_crew_share_pct",
            "asm_per_employee_thousands",
            "departures",
            "passengers",
            "asm",
            "rpm",
            "aircraft_count",
            "total_employees",
            "flight_crew_employees",
            "db1b_quarters",
            "ontime_months",
            "p12_quarters",
            "p6_quarters",
        ],
        "float64",
    ),
}


def t100_metrics(carrier, year, departures, passengers, asm, rpm, airports, destinations, miles):
    """The columns T-100 alone determines; ``miles`` is departure miles."""
    return {
        "carrier": carrier,
        "carrier_name": T100_NAMES[carrier],
        "year": year,
        "network_density_departures_per_airport_day": departures / airports / 365,
        "total_destinations": destinations,
        "average_sector_miles": miles / departures,
        "load_factor_pct": rpm / asm * 100,
        "departures": departures,
        "passengers": passengers,
        "asm": asm,
        "rpm": rpm,
    }


AA_2021_T100 = t100_metrics("AA", 2021, 1200, 8500, 6_850_000, 4_890_000, 6, 8, 685_000)
DL_2021_T100 = t100_metrics("DL", 2021, 1500, 12000, 1_500_000, 1_200_000, 5, 6, 150_000)
AA_2022_T100 = t100_metrics("AA", 2022, 1200, 8000, 3_400_000, 2_200_000, 2, 2, 340_000)
DL_2022_T100 = t100_metrics("DL", 2022, 1000, 8000, 3_000_000, 2_400_000, 1, 2, 300_000)

AA_2021 = AA_2021_T100 | {
    "unit_cost_per_asm_cents": 2_000_000 / 6_850_000 * 100,
    "yield_per_rpm_cents": 1_000_000 / 4_890_000 * 100,
    "operating_revenue_per_sector_usd": 2_400_000 / 1200,
    "average_fare_including_ancillary_usd": 330 + 160_000 / 8500,
    "average_top5_airport_cbd_distance_miles": 10.0,
    "departure_punctuality_pct": 13 / 16 * 100,
    "arrival_punctuality_pct": 15 / 16 * 100,
    "passengers_per_flight_crew_employee": 8500 / 110,
    "aircraft_hours_per_aircraft_day": 120 / (5 * 365),
    "fleet_uniformity_pct": 3 / 5 * 100,
    "aircraft_sectors_per_aircraft_day": 1200 / (5 * 365),
    "passengers_per_employee": 8500 / 500,
    "employees_per_aircraft": 500 / 5,
    "personnel_cost_per_asm_cents": 200_000 / 6_850_000 * 100,
    "flight_crew_share_pct": 110 / 500 * 100,
    "asm_per_employee_thousands": 6_850_000 / 500 * (1 / 1000),
    "aircraft_count": 5,
    "total_employees": 500,
    "flight_crew_employees": 110,
    "db1b_quarters": 4,
    "ontime_months": 12,
    "p12_quarters": 4,
    "p6_quarters": 4,
}
DL_2021 = DL_2021_T100 | {
    "passengers_per_flight_crew_employee": 12000 / 10,
    "aircraft_hours_per_aircraft_day": 150 / (3 * 365),
    "fleet_uniformity_pct": 2 / 3 * 100,
    "aircraft_sectors_per_aircraft_day": 1500 / (3 * 365),
    "passengers_per_employee": 12000 / 50,
    "employees_per_aircraft": 50 / 3,
    "flight_crew_share_pct": 10 / 50 * 100,
    "asm_per_employee_thousands": 1_500_000 / 50 * (1 / 1000),
    "aircraft_count": 3,
    "total_employees": 50,
    "flight_crew_employees": 10,
    "db1b_quarters": 3,
    "ontime_months": 11,
    "p12_quarters": 3,
    "p6_quarters": 3,
}
DL_2022 = DL_2022_T100 | {
    "average_fare_including_ancillary_usd": 150.0,
    "passengers_per_flight_crew_employee": 8000 / 10,
    "aircraft_hours_per_aircraft_day": 100 / 365,
    "fleet_uniformity_pct": 100.0,
    "aircraft_sectors_per_aircraft_day": 1000 / 365,
    "employees_per_aircraft": 0.0,
    "aircraft_count": 1,
    "total_employees": 0,
    "flight_crew_employees": 10,
    "db1b_quarters": 4,
    "p6_quarters": 2,
}

TEMPLATE_DTYPES = {
    "carrier": "string",
    "carrier_name": "string",
    "year": "int64",
    "airport": "string",
    "airport_rank": "float64",
    "departures": "float64",
    "distance_to_cbd_miles": "float64",
    "notes": "object",
}
TEMPLATE_AIRPORTS = [
    ("AA", 2021, "ATL", 1, 450),
    ("AA", 2021, "BOS", 2, 250),
    ("AA", 2021, "CLT", 3, 200),
    ("AA", 2021, "DEN", 4, 150),
    ("AA", 2021, "EWR", 5, 100),
    ("AA", 2022, "ORD", 1, 700),
    ("AA", 2022, "ATL", 2, 500),
    ("DL", 2021, "ATL", 1, 500),
    ("DL", 2021, "BOS", 2, 400),
    ("DL", 2021, "CLT", 3, 300),
    ("DL", 2021, "DTW", 4, 200),
    ("DL", 2021, "MSP", 5, 100),
    ("DL", 2022, "LAX", 1, 1000),
]
TEMPLATE_INDEX = [0, 1, 2, 3, 4, 7, 6, 8, 9, 10, 11, 12, 13]


def expected_template(rows=13):
    return expect(
        TEMPLATE_DTYPES,
        [
            (carrier, T100_NAMES[carrier], year, airport, rank, departures, NAN, "")
            for carrier, year, airport, rank, departures in TEMPLATE_AIRPORTS[:rows]
        ],
        index=TEMPLATE_INDEX[:rows],
    )


T100_COUNTS = {"t100_files": 4, "t100_rows_read": 20, "t100_rows_kept": 19}
EVERY_COUNT = T100_COUNTS | {
    "db1b_rows_read": 14,
    "ontime_rows_read": 28,
    "p12_rows_read": 11,
    "p6_rows_read": 12,
    "p10_rows_read": 5,
    "b43_rows_read": 11,
}


# ------------------------------------------------------------------------------------ tests


def test_build_raw_metrics_pins_every_input_at_the_default_thresholds(every_input):
    metrics, template, counts = build_raw_metrics(**every_input, **SELECTION)

    assert_pinned(metrics, expect(METRIC_DTYPES, [AA_2021, DL_2021, AA_2022_T100, DL_2022]))
    assert_pinned(template, expected_template())
    assert counts == EVERY_COUNT


def test_build_raw_metrics_pins_explicit_thresholds_and_marketing_carrier(every_input):
    metrics, template, counts = build_raw_metrics(
        **every_input,
        **SELECTION,
        min_departures=1200,
        min_db1b_quarters=3,
        min_ontime_months=11,
        ontime_carrier_basis="marketing",
    )

    aa_2021 = AA_2021 | {"departure_punctuality_pct": 100.0, "arrival_punctuality_pct": 100.0}
    dl_2021 = DL_2021 | {
        "average_fare_including_ancillary_usd": 375.0,
        "departure_punctuality_pct": 11 / 15 * 100,
        "arrival_punctuality_pct": 13 / 15 * 100,
    }
    assert_pinned(metrics, expect(METRIC_DTYPES, [aa_2021, dl_2021, AA_2022_T100]))
    assert_pinned(template, expected_template(rows=12))
    assert counts == EVERY_COUNT


def test_build_raw_metrics_pins_the_frame_from_t100_alone(t100_inputs):
    metrics, template, counts = build_raw_metrics(t100_inputs=t100_inputs, **SELECTION)

    assert_pinned(
        metrics,
        expect(METRIC_DTYPES, [AA_2021_T100, DL_2021_T100, AA_2022_T100, DL_2022_T100]),
    )
    assert_pinned(template, expected_template())
    assert counts == T100_COUNTS | dict.fromkeys(list(EVERY_COUNT)[3:], 0)
