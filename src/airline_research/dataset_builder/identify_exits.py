"""Match route-quarter flight observations to monthly route-exit events."""

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..paths import default_project_root
from ..route_exits.domain import MonthlyExitOptions
from ..route_exits.use_cases import run_monthly_exit_analysis
from .commands.domain import (
    ExitMatchOptions,
    default_combined_output_path,
    default_exit_output_path,
    default_raw_data_dir,
)
from .commands.use_cases import (
    ExitMatchDependencies,
    run_exit_match,
)

PROJECT_ROOT = Path(__file__).absolute().parents[3]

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
    result = df.copy()
    dates = pd.to_datetime(result[year_month_col], errors="coerce")
    result["year"] = dates.dt.year.astype("Int64")
    result["quarter"] = dates.dt.quarter.astype("Int64")
    result["year_quarter"] = dates.dt.to_period("Q")
    return result


def exits_pipeline(*, download: bool = False) -> pd.DataFrame:
    return exits_pipeline_with_raw(
        default_project_root().joinpath("data", "raw"), download=download
    )


def exits_pipeline_with_raw(
    raw_data_dir: Path, *, download: bool = False
) -> pd.DataFrame:
    options = MonthlyExitOptions(
        t100=(str(raw_data_dir / "t100"),),
        marketing_data=raw_data_dir / "marketing_on_time",
        download_marketing_data=download,
    )
    events, _ = run_monthly_exit_analysis(options)
    return events


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Match flight rows to route exits")
    parser.add_argument("--raw-data-dir", type=Path, default=default_raw_data_dir())
    parser.add_argument(
        "--input-path",
        type=Path,
        default=default_combined_output_path(),
    )
    parser.add_argument(
        "--output-path",
        type=Path,
        default=default_exit_output_path(),
    )
    return parser


def read_flights_workbook(path: Path) -> pd.DataFrame:
    return pd.read_excel(path)


@dataclass(slots=True, kw_only=True, frozen=True)
class ExitMatcher:
    raw_data_dir: Path

    def __call__(self, flights: pd.DataFrame) -> pd.DataFrame:
        return label_affected_routes(
            flights, exits_pipeline_with_raw(self.raw_data_dir)
        )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    options = ExitMatchOptions(
        raw_data_dir=args.raw_data_dir,
        input_path=args.input_path,
        output_path=args.output_path,
    )
    match = (
        match_flights_exit
        if options.raw_data_dir == PROJECT_ROOT / "data" / "raw"
        else ExitMatcher(raw_data_dir=options.raw_data_dir)
    )
    run_exit_match(
        options,
        ExitMatchDependencies(
            read_workbook=read_flights_workbook,
            match=match,
        ),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
