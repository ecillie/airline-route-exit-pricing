"""Match route-quarter flight observations to monthly route-exit events."""

from pathlib import Path

import pandas as pd

from src.route_exits.cli import run_analysis


PROJECT_ROOT = Path(__file__).resolve().parents[2]

EXIT_DETAIL_COLUMNS = [
    "airline",
    "exit_start_month",
    "return_month",
    "year_quarter_exit",
    "year_quarter_return",
    "exit_status",
    "observed_absence_months",
    "active_months_in_prior_12",
    "departures_in_prior_12",
    "seats_in_prior_12",
    "passengers_in_prior_12",
    "competing_airline_count_at_exit",
    "competing_airlines_at_exit",
    "competing_departures_at_exit",
    "continued_by_other_airline_after_exit",
    "continuous_other_airline_service_months",
    "continuous_other_airline_service_through",
    "other_airline_continuation_status",
    "airlines_during_continuous_service",
]


def match_flights_exit(
    flights: pd.DataFrame,
    exits: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Attach exit details and an affected-period indicator to flights."""
    if exits is None:
        exits = exits_pipeline()
    return label_affected_routes(flights, exits)


def label_affected_routes(
    flights: pd.DataFrame,
    exits: pd.DataFrame,
) -> pd.DataFrame:
    """Flag quarters from an exit through the quarter before a return."""
    flights = flights.copy()
    exits = exits.copy()

    flights["year_quarter"] = pd.PeriodIndex(
        flights["year"].astype(int).astype(str)
        + "Q"
        + flights["quarter"].astype(int).astype(str),
        freq="Q",
    )

    exits["year_quarter_exit"] = pd.to_datetime(
        exits["exit_start_month"],
        errors="coerce",
    ).dt.to_period("Q")
    exits["year_quarter_return"] = pd.to_datetime(
        exits["return_month"],
        errors="coerce",
    ).dt.to_period("Q")

    available_columns = [
        "route",
        "carrier",
        *[column for column in EXIT_DETAIL_COLUMNS if column in exits.columns],
    ]
    before = len(flights)
    flights = flights.merge(
        exits[available_columns],
        on=["route", "carrier"],
        how="left",
        validate="many_to_one",
    )

    if len(flights) != before:
        raise AssertionError("Exit matching changed the number of flight rows")

    flights["affected"] = (
        flights["year_quarter_exit"].notna()
        & (flights["year_quarter"] >= flights["year_quarter_exit"])
        & (
            flights["year_quarter_return"].isna()
            | (flights["year_quarter"] < flights["year_quarter_return"])
        )
    ).astype("int8")

    return flights


def year_month_to_year_quarter(
    df: pd.DataFrame,
    year_month_col: str,
) -> pd.DataFrame:
    """Add year, quarter, and quarterly Period columns from a month field."""
    result = df.copy()
    dates = pd.to_datetime(result[year_month_col], errors="coerce")
    result["year"] = dates.dt.year.astype("Int64")
    result["quarter"] = dates.dt.quarter.astype("Int64")
    result["year_quarter"] = dates.dt.to_period("Q")
    return result


def exits_pipeline(*, download: bool = False) -> pd.DataFrame:
    """Run the deterministic monthly exit analysis from local raw files."""
    args = [
        "--t100",
        str(PROJECT_ROOT / "data" / "raw" / "t100"),
        "--carrier-level",
        "marketing",
        "--marketing-data",
        str(PROJECT_ROOT / "data" / "raw" / "marketing_on_time"),
        "--min-absence-months",
        "12",
        "--min-active-departures",
        "1",
        "--min-active-months-before-exit",
        "12",
        "--min-performed-flights-before-exit",
        "10",
        "--service-classes",
        "F",
    ]
    if download:
        args.append("--download-marketing-data")
    return run_analysis(args)


if __name__ == "__main__":
    input_path = PROJECT_ROOT / "output" / "combined_flight_data.xlsx"
    output_path = PROJECT_ROOT / "output" / "flights_with_exits.xlsx"
    matched_flights = match_flights_exit(pd.read_excel(input_path))
    matched_flights.to_excel(output_path, index=False)
