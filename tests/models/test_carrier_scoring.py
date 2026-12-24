"""Pin the three score tables carrier scoring builds from a small hand-built table."""

import pandas as pd

from airline_research.business_model.scoring import score_business_models

FORM41_T100 = "Form 41 P-1.2 / T-100"
T100 = "T-100"
ONTIME = "BTS Marketing Carrier On-Time Performance"
T100_P10 = "T-100 / Form 41 P-10"
T100_B43 = "T-100 / Form 41 B-43"
PROXY = "public_data_proxy"

# metric, index, higher_is_fsnc, source, implementation_status
METRICS = [
    ("unit_cost_per_asm_cents", "revenue", True, FORM41_T100, "direct"),
    ("yield_per_rpm_cents", "revenue", True, FORM41_T100, "direct"),
    ("operating_revenue_per_sector_usd", "revenue", True, FORM41_T100, "direct"),
    ("average_fare_including_ancillary_usd", "revenue", True, "DB1B / Form 41 P-1.2", PROXY),
    ("network_density_departures_per_airport_day", "connectivity", True, T100, "direct"),
    ("total_destinations", "connectivity", True, T100, "direct"),
    ("average_sector_miles", "connectivity", True, T100, "direct"),
    (
        "average_top5_airport_cbd_distance_miles",
        "convenience",
        False,
        "Manual airport-CBD distance table",
        "manual_input",
    ),
    ("departure_punctuality_pct", "convenience", False, ONTIME, "direct"),
    ("arrival_punctuality_pct", "convenience", False, ONTIME, "direct"),
    ("load_factor_pct", "comfort", False, T100, "direct"),
    ("passengers_per_flight_crew_employee", "comfort", False, T100_P10, PROXY),
    ("aircraft_hours_per_aircraft_day", "aircraft", False, T100_B43, PROXY),
    ("fleet_uniformity_pct", "aircraft", False, "Form 41 B-43", "direct"),
    ("aircraft_sectors_per_aircraft_day", "aircraft", False, T100_B43, "direct"),
    ("passengers_per_employee", "labor", False, T100_P10, "direct"),
    ("employees_per_aircraft", "labor", True, "Form 41 P-10 / B-43", "direct"),
    ("personnel_cost_per_asm_cents", "labor", True, "Form 41 P-6 / T-100", "direct"),
    ("flight_crew_share_pct", "labor", False, "Form 41 P-10", PROXY),
    ("asm_per_employee_thousands", "labor", False, T100_P10, "direct"),
]

# One entry per raw row: AA 2018, DL 2018, NK 2018, AA 2019.
CARRIERS = ["AA", "DL", "NK", "AA"]
NAMES = ["American", "Delta", "Spirit", "American"]
YEARS = [2018, 2018, 2018, 2019]


def _raw_metrics() -> pd.DataFrame:
    """Every metric rises 1 to 4 down the rows; DL alone lacks unit cost."""
    values = {metric: [1.0, 2.0, 3.0, 4.0] for metric, *_ in METRICS}
    values["unit_cost_per_asm_cents"] = [1.0, None, 3.0, 4.0]
    # The padded lower-case code must be normalized to "AA".
    return pd.DataFrame(
        {"carrier": [" aa ", "DL", "NK", "AA"], "carrier_name": NAMES, "year": YEARS, **values}
    )


def _expected_metric_scores() -> pd.DataFrame:
    rows = []
    for metric, index, higher, source, status in METRICS:
        raw = [1.0, 2.0, 3.0, 4.0]
        ranks = [0.0, 0.333, 0.667, 1.0] if higher else [1.0, 0.667, 0.333, 0.0]
        if metric == "unit_cost_per_asm_cents":
            raw = [1.0, None, 3.0, 4.0]
            ranks = [0.0, None, 0.5, 1.0]
        for row in range(4):
            rows.append(
                {
                    "carrier": CARRIERS[row],
                    "carrier_name": NAMES[row],
                    "year": YEARS[row],
                    "index": index,
                    "metric": metric,
                    "raw_value": raw[row],
                    "percent_rank": ranks[row],
                    "higher_is_fsnc": higher,
                    "direction": "higher_to_fsnc" if higher else "higher_to_lcc",
                    "source": source,
                    "implementation_status": status,
                }
            )
    return pd.DataFrame(rows)


def _assert_table(actual: pd.DataFrame, expected: pd.DataFrame) -> None:
    pd.testing.assert_frame_equal(actual.reset_index(drop=True), expected, check_dtype=False)


def test_three_score_tables():
    results = score_business_models(_raw_metrics())

    _assert_table(results.metric_scores, _expected_metric_scores())
    # Sorted by year, then spectrum score.
    _assert_table(
        results.carrier_year_indices,
        pd.DataFrame(
            {
                "carrier": ["NK", "DL", "AA", "AA"],
                "carrier_name": ["Spirit", "Delta", "American", "American"],
                "year": [2018, 2018, 2018, 2019],
                "revenue_index": [0.62525, 0.333, 0.0, 1.0],
                "connectivity_index": [0.667, 0.333, 0.0, 1.0],
                "convenience_index": [0.333, 0.667, 1.0, 0.0],
                "comfort_index": [0.333, 0.667, 1.0, 0.0],
                "aircraft_index": [0.333, 0.667, 1.0, 0.0],
                "labor_index": [0.4666, 0.5334, 0.6, 0.4],
                "revenue_coverage": [1.0, 0.75, 1.0, 1.0],
                "connectivity_coverage": [1.0, 1.0, 1.0, 1.0],
                "convenience_coverage": [1.0, 1.0, 1.0, 1.0],
                "comfort_coverage": [1.0, 1.0, 1.0, 1.0],
                "aircraft_coverage": [1.0, 1.0, 1.0, 1.0],
                "labor_coverage": [1.0, 1.0, 1.0, 1.0],
                "revenue_complete": [True, False, True, True],
                "connectivity_complete": [True, True, True, True],
                "convenience_complete": [True, True, True, True],
                "comfort_complete": [True, True, True, True],
                "aircraft_complete": [True, True, True, True],
                "labor_complete": [True, True, True, True],
                "spectrum_score": [0.459641667, 0.5334, 0.6, 0.4],
                "index_standard_deviation": [0.154004125, 0.163625915, 0.489897949, 0.489897949],
                "indices_present": [6, 6, 6, 6],
                "score_complete": [True, False, True, True],
            }
        ).rename_axis(columns="index"),
    )
    # AA averages its two years; sorted by spectrum score.
    _assert_table(
        results.carrier_scores,
        pd.DataFrame(
            {
                "carrier": ["NK", "AA", "DL"],
                "carrier_name": ["Spirit", "American", "Delta"],
                "revenue_index": [0.62525, 0.5, 0.333],
                "connectivity_index": [0.667, 0.5, 0.333],
                "convenience_index": [0.333, 0.5, 0.667],
                "comfort_index": [0.333, 0.5, 0.667],
                "aircraft_index": [0.333, 0.5, 0.667],
                "labor_index": [0.4666, 0.5, 0.5334],
                "revenue_coverage": [1.0, 1.0, 0.75],
                "connectivity_coverage": [1.0, 1.0, 1.0],
                "convenience_coverage": [1.0, 1.0, 1.0],
                "comfort_coverage": [1.0, 1.0, 1.0],
                "aircraft_coverage": [1.0, 1.0, 1.0],
                "labor_coverage": [1.0, 1.0, 1.0],
                "revenue_complete": [True, True, False],
                "connectivity_complete": [True, True, True],
                "convenience_complete": [True, True, True],
                "comfort_complete": [True, True, True],
                "aircraft_complete": [True, True, True],
                "labor_complete": [True, True, True],
                "years_present": [1, 2, 1],
                "spectrum_score": [0.459641667, 0.5, 0.5334],
                "index_standard_deviation": [0.154004125, 0.0, 0.163625915],
                "indices_present": [6, 6, 6],
                "score_complete": [True, True, False],
                "spectrum_side": ["closer_to_lcc", "midpoint", "partial_closer_to_fsnc"],
            }
        ),
    )
