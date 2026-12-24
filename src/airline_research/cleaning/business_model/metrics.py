"""The paper's 20 carrier-year measures, defined and built from the source summaries."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .cbd import cbd_template, match_cbd_distances
from .db1b import summarize_db1b_carrier_years
from .form41 import (
    summarize_b43_carrier_years,
    summarize_p6_carrier_years,
    summarize_p10_carrier_years,
    summarize_p12_carrier_years,
)
from .on_time import summarize_ontime_carrier_years
from .t100 import summarize_t100_carrier_years


@dataclass(slots=True, frozen=True)
class MetricSpec:
    name: "str"
    index: "str"
    higher_is_fsnc: "bool"
    source: "str"
    description: "str"
    implementation_status: "str" = "direct"


METRIC_SPECS = (
    MetricSpec(
        "unit_cost_per_asm_cents",
        "revenue",
        True,
        "Form 41 P-1.2 / T-100",
        "Operating expense divided by available seat miles, in cents.",
    ),
    MetricSpec(
        "yield_per_rpm_cents",
        "revenue",
        True,
        "Form 41 P-1.2 / T-100",
        "Scheduled passenger revenue divided by revenue passenger miles, in cents.",
    ),
    MetricSpec(
        "operating_revenue_per_sector_usd",
        "revenue",
        True,
        "Form 41 P-1.2 / T-100",
        "Operating revenue divided by performed departures.",
    ),
    MetricSpec(
        "average_fare_including_ancillary_usd",
        "revenue",
        True,
        "DB1B / Form 41 P-1.2",
        "Passenger-weighted DB1B market fare plus baggage and cancellation fees per passenger.",
        "public_data_proxy",
    ),
    MetricSpec(
        "network_density_departures_per_airport_day",
        "connectivity",
        True,
        "T-100",
        "Performed departures divided by served origin airports and calendar days.",
    ),
    MetricSpec(
        "total_destinations",
        "connectivity",
        True,
        "T-100",
        "Distinct airports served during the year.",
    ),
    MetricSpec(
        "average_sector_miles",
        "connectivity",
        True,
        "T-100",
        "Departure-weighted nonstop segment distance.",
    ),
    MetricSpec(
        "average_top5_airport_cbd_distance_miles",
        "convenience",
        False,
        "Manual airport-CBD distance table",
        "Mean CBD distance for the five airports with the most carrier departures.",
        "manual_input",
    ),
    MetricSpec(
        "departure_punctuality_pct",
        "convenience",
        False,
        "BTS Marketing Carrier On-Time Performance",
        "Share of performed flights departing less than 15 minutes late; "
        "operating carrier by default.",
    ),
    MetricSpec(
        "arrival_punctuality_pct",
        "convenience",
        False,
        "BTS Marketing Carrier On-Time Performance",
        "Share of non-diverted performed flights arriving less than 15 minutes late; "
        "operating carrier by default.",
    ),
    MetricSpec(
        "load_factor_pct",
        "comfort",
        False,
        "T-100",
        "Revenue passenger miles divided by available seat miles.",
    ),
    MetricSpec(
        "passengers_per_flight_crew_employee",
        "comfort",
        False,
        "T-100 / Form 41 P-10",
        "Enplaned passengers divided by P-10 pilots and other flight personnel; "
        "cabin-crew override recommended.",
        "public_data_proxy",
    ),
    MetricSpec(
        "aircraft_hours_per_aircraft_day",
        "aircraft",
        False,
        "T-100 / Form 41 B-43",
        "Airborne hours divided by active aircraft and calendar days.",
        "public_data_proxy",
    ),
    MetricSpec(
        "fleet_uniformity_pct",
        "aircraft",
        False,
        "Form 41 B-43",
        "Share of active aircraft in the carrier's most common aircraft family.",
    ),
    MetricSpec(
        "aircraft_sectors_per_aircraft_day",
        "aircraft",
        False,
        "T-100 / Form 41 B-43",
        "Performed departures divided by active aircraft and calendar days.",
    ),
    MetricSpec(
        "passengers_per_employee",
        "labor",
        False,
        "T-100 / Form 41 P-10",
        "Enplaned passengers divided by total employees.",
    ),
    MetricSpec(
        "employees_per_aircraft",
        "labor",
        True,
        "Form 41 P-10 / B-43",
        "Total employees divided by active aircraft.",
    ),
    MetricSpec(
        "personnel_cost_per_asm_cents",
        "labor",
        True,
        "Form 41 P-6 / T-100",
        "Salaries and related benefits divided by available seat miles, in cents.",
    ),
    MetricSpec(
        "flight_crew_share_pct",
        "labor",
        False,
        "Form 41 P-10",
        "P-10 pilots and other flight personnel divided by total employees; "
        "cabin-crew override recommended.",
        "public_data_proxy",
    ),
    MetricSpec(
        "asm_per_employee_thousands",
        "labor",
        False,
        "T-100 / Form 41 P-10",
        "Available seat miles per employee, in thousands.",
    ),
)


def _safe_ratio(numerator: pd.Series, denominator: pd.Series, multiplier: float = 1) -> pd.Series:
    result = numerator / denominator.replace(0, np.nan) * multiplier
    return result.replace([np.inf, -np.inf], np.nan)


def build_raw_metrics(
    *,
    t100_inputs: Sequence[str | Path],
    db1b_inputs: Sequence[str | Path] | None = None,
    ontime_inputs: Sequence[str | Path] | None = None,
    p12_inputs: Sequence[str | Path] | None = None,
    p6_inputs: Sequence[str | Path] | None = None,
    p10_inputs: Sequence[str | Path] | None = None,
    b43_inputs: Sequence[str | Path] | None = None,
    cbd_folder: str | Path | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    carriers: set[str] | None = None,
    min_departures: float = 1_000,
    min_db1b_quarters: int = 4,
    min_ontime_months: int = 12,
    ontime_carrier_basis: str = "operating",
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    if carriers is not None:
        carriers = {carrier.strip().upper() for carrier in carriers}
    t100, top_airports, t100_stats = summarize_t100_carrier_years(
        t100_inputs,
        start_year=start_year,
        end_year=end_year,
        carriers=carriers,
        min_departures=min_departures,
    )
    p12, p12_rows = summarize_p12_carrier_years(
        p12_inputs, start_year=start_year, end_year=end_year, carriers=carriers
    )
    p6, p6_rows = summarize_p6_carrier_years(
        p6_inputs, start_year=start_year, end_year=end_year, carriers=carriers
    )
    p10, p10_rows = summarize_p10_carrier_years(
        p10_inputs, start_year=start_year, end_year=end_year, carriers=carriers
    )
    b43, b43_rows = summarize_b43_carrier_years(
        b43_inputs, start_year=start_year, end_year=end_year, carriers=carriers
    )
    fares, db1b_rows = summarize_db1b_carrier_years(
        db1b_inputs,
        start_year=start_year,
        end_year=end_year,
        carriers=carriers,
        min_quarters=min_db1b_quarters,
    )
    ontime, ontime_rows = summarize_ontime_carrier_years(
        ontime_inputs,
        start_year=start_year,
        end_year=end_year,
        carriers=carriers,
        min_months=min_ontime_months,
        carrier_basis=ontime_carrier_basis,
    )
    cbd = match_cbd_distances(cbd_folder, top_airports)

    metrics = t100.copy()
    for extra in (p12, p6, p10, b43, fares, ontime, cbd):
        if extra.empty:
            continue
        duplicate_names = [
            column
            for column in extra.columns
            if column in metrics.columns and column not in {"carrier", "year"}
        ]
        extra = extra.drop(columns=duplicate_names)
        metrics = metrics.merge(extra, on=["carrier", "year"], how="left")

    def series(name: str) -> pd.Series:
        return (
            pd.to_numeric(metrics[name], errors="coerce")
            if name in metrics
            else pd.Series(np.nan, index=metrics.index, dtype=float)
        )

    metrics["unit_cost_per_asm_cents"] = _safe_ratio(
        series("operating_expense_usd"), metrics["asm"], 100
    )
    metrics["yield_per_rpm_cents"] = _safe_ratio(
        series("passenger_revenue_usd"), metrics["rpm"], 100
    )
    metrics["operating_revenue_per_sector_usd"] = _safe_ratio(
        series("operating_revenue_usd"), metrics["departures"]
    )
    ancillary = series("baggage_fees_usd").fillna(0) + series(
        "reservation_cancellation_fees_usd"
    ).fillna(0)
    ancillary_per_passenger = _safe_ratio(ancillary, metrics["passengers"])
    metrics["average_fare_including_ancillary_usd"] = (
        series("db1b_average_fare_usd") + ancillary_per_passenger
    )
    metrics["passengers_per_flight_crew_employee"] = _safe_ratio(
        metrics["passengers"], series("flight_crew_employees")
    )
    metrics["aircraft_hours_per_aircraft_day"] = _safe_ratio(
        metrics["aircraft_hours"], series("aircraft_count") * metrics["days_in_year"]
    )
    metrics["aircraft_sectors_per_aircraft_day"] = _safe_ratio(
        metrics["departures"], series("aircraft_count") * metrics["days_in_year"]
    )
    metrics["passengers_per_employee"] = _safe_ratio(
        metrics["passengers"], series("total_employees")
    )
    metrics["employees_per_aircraft"] = _safe_ratio(
        series("total_employees"), series("aircraft_count")
    )
    metrics["personnel_cost_per_asm_cents"] = _safe_ratio(
        series("personnel_cost_usd"), metrics["asm"], 100
    )
    metrics["flight_crew_share_pct"] = _safe_ratio(
        series("flight_crew_employees"), series("total_employees"), 100
    )
    metrics["asm_per_employee_thousands"] = _safe_ratio(
        metrics["asm"], series("total_employees"), 1 / 1000
    )

    metric_columns = [metric.name for metric in METRIC_SPECS]
    diagnostic_columns = [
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
    ]
    for column in metric_columns + diagnostic_columns:
        if column not in metrics:
            metrics[column] = np.nan
    output_columns = [
        "carrier",
        "carrier_name",
        "year",
        *metric_columns,
        *diagnostic_columns,
    ]
    diagnostics = {
        "t100_files": t100_stats["files"],
        "t100_rows_read": t100_stats["rows_read"],
        "t100_rows_kept": t100_stats["rows_kept"],
        "db1b_rows_read": db1b_rows,
        "ontime_rows_read": ontime_rows,
        "p12_rows_read": p12_rows,
        "p6_rows_read": p6_rows,
        "p10_rows_read": p10_rows,
        "b43_rows_read": b43_rows,
    }
    return (
        metrics[output_columns].sort_values(["year", "carrier"]).reset_index(drop=True),
        cbd_template(top_airports),
        diagnostics,
    )
