"""Match route-quarter flight observations to monthly route-exit events."""

from pathlib import Path

import pandas as pd

from ...util.parquet_tables import read_table
from ..route_exits import run_exit_model

PROJECT_ROOT = Path(__file__).absolute().parents[4]

EXIT_DETAIL_COLUMNS = (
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
)


def match_flights_exit(
    flights: pd.DataFrame,
    exits: pd.DataFrame | None = None,
) -> pd.DataFrame:
    if exits is None:
        exits = exits_pipeline()
    return label_affected_routes(flights, exits)


def label_affected_routes(
    flights: pd.DataFrame,
    exits: pd.DataFrame,
) -> pd.DataFrame:
    flights = flights.copy()
    exits = exits.copy()

    flights["year_quarter"] = pd.PeriodIndex(
        flights["year"].astype(int).astype(str) + "Q" + flights["quarter"].astype(int).astype(str),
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
    result = df.copy()
    dates = pd.to_datetime(result[year_month_col], errors="coerce")
    result["year"] = dates.dt.year.astype("Int64")
    result["quarter"] = dates.dt.quarter.astype("Int64")
    result["year_quarter"] = dates.dt.to_period("Q")
    return result


def exits_pipeline(
    *,
    cleaned_base_dir: Path | None = None,
    base_dir: Path | None = None,
) -> pd.DataFrame:
    """Run the exit model on the cleaned tables and read back the events it wrote."""
    (path,) = run_exit_model(cleaned_base_dir=cleaned_base_dir, base_dir=base_dir).values()
    return read_table(path.parent.name, path.stem, base_dir=path.parent.parent)
