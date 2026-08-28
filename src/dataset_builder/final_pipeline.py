"""Build the research-ready flight, exit, and carrier-type panel."""

import json
from pathlib import Path

import pandas as pd

from src.dataset_builder.assign_carrier_category import add_carrier_type
from src.dataset_builder.flights_pipeline import MERGE_KEYS, flight_pipeline
from src.dataset_builder.identify_exits import match_flights_exit


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "output" / "initial_flights.xlsx"
DEFAULT_DIAGNOSTICS_DIR = PROJECT_ROOT / "output" / "dataset_builder"


def _coverage_table(flights: pd.DataFrame, group_columns: list[str]) -> pd.DataFrame:
    audit = flights.copy()
    audit["db1b_matched_in_coverage"] = (
        audit["db1b_matched"] * audit["db1b_in_coverage"]
    )
    audit["affected_with_fare"] = (
        audit["affected"] * audit["db1b_matched"]
    )
    table = (
        audit.groupby(group_columns, as_index=False, observed=True)
        .agg(
            observations=("route", "size"),
            t100_matched_rows=("t100_matched", "sum"),
            db1b_coverage_rows=("db1b_in_coverage", "sum"),
            db1b_matched_rows=("db1b_matched_in_coverage", "sum"),
            affected_rows=("affected", "sum"),
            affected_rows_with_fare=("affected_with_fare", "sum"),
        )
    )
    table["t100_match_rate"] = (
        table["t100_matched_rows"] / table["observations"]
    )
    table["db1b_match_rate_in_coverage"] = (
        table["db1b_matched_rows"]
        / table["db1b_coverage_rows"].replace(0, pd.NA)
    )
    return table


def write_diagnostics(
    flights: pd.DataFrame,
    diagnostics_dir: str | Path = DEFAULT_DIAGNOSTICS_DIR,
) -> dict[str, object]:
    """Write merge-coverage and affected-observation audit artifacts."""
    diagnostics_dir = Path(diagnostics_dir)
    diagnostics_dir.mkdir(parents=True, exist_ok=True)

    by_carrier = _coverage_table(flights, ["carrier"])
    by_quarter = _coverage_table(flights, ["year", "quarter"])
    by_carrier.to_csv(
        diagnostics_dir / "merge_coverage_by_carrier.csv",
        index=False,
    )
    by_quarter.to_csv(
        diagnostics_dir / "merge_coverage_by_quarter.csv",
        index=False,
    )

    affected = flights.loc[flights["affected"].eq(1)].copy()
    affected.to_csv(
        diagnostics_dir / "affected_observations.csv",
        index=False,
    )

    event_keys = [
        "route",
        "carrier",
        "airline",
        "exit_start_month",
        "return_month",
        "exit_status",
    ]
    available_event_keys = [column for column in event_keys if column in affected]
    if affected.empty:
        event_summary = pd.DataFrame(
            columns=available_event_keys
            + [
                "first_affected_quarter",
                "last_affected_quarter",
                "affected_observations",
                "affected_departures",
                "affected_db1b_passengers",
            ]
        )
    else:
        event_summary = (
            affected.groupby(
                available_event_keys,
                as_index=False,
                dropna=False,
                observed=True,
            )
            .agg(
                first_affected_quarter=("year_quarter", "min"),
                last_affected_quarter=("year_quarter", "max"),
                affected_observations=("route", "size"),
                affected_departures=("departures", "sum"),
                affected_db1b_passengers=("db1b_passengers", "sum"),
            )
        )
    event_summary.to_csv(
        diagnostics_dir / "affected_event_summary.csv",
        index=False,
    )

    duplicate_keys = int(flights.duplicated(MERGE_KEYS).sum())
    periods = pd.PeriodIndex(
        flights["year"].astype(int).astype(str)
        + "Q"
        + flights["quarter"].astype(int).astype(str),
        freq="Q",
    )
    db1b_coverage_rows = int(flights["db1b_in_coverage"].sum())
    db1b_matched_in_coverage = int(
        (
            flights["db1b_matched"].eq(1)
            & flights["db1b_in_coverage"].eq(1)
        ).sum()
    )
    diagnostics = {
        "rows": int(len(flights)),
        "columns": int(len(flights.columns)),
        "duplicate_merge_keys": duplicate_keys,
        "first_period": str(periods.min()),
        "last_period": str(periods.max()),
        "carriers": sorted(flights["carrier"].dropna().unique().tolist()),
        "t100_matched_rows": int(flights["t100_matched"].sum()),
        "t100_match_rate": float(flights["t100_matched"].mean()),
        "db1b_coverage_rows": db1b_coverage_rows,
        "db1b_matched_rows_in_coverage": db1b_matched_in_coverage,
        "db1b_match_rate_in_coverage": (
            db1b_matched_in_coverage / db1b_coverage_rows
            if db1b_coverage_rows
            else None
        ),
        "structural_db1b_missing_rows_after_2025q2": int(
            flights["db1b_in_coverage"].eq(0).sum()
        ),
        "affected_rows": int(flights["affected"].sum()),
        "affected_events": int(len(event_summary)),
        "unclassified_carrier_rows": int(
            flights["is_carrier_type_classified"].eq(0).sum()
        ),
        "t100_attribution_method_counts": {
            str(key): int(value)
            for key, value in flights["t100_attribution_method"]
            .fillna("unmatched")
            .value_counts()
            .sort_index()
            .items()
        },
    }
    with (diagnostics_dir / "diagnostics.json").open("w") as handle:
        json.dump(diagnostics, handle, indent=2)
        handle.write("\n")

    if duplicate_keys:
        raise ValueError(f"Final panel has {duplicate_keys} duplicate merge keys")
    return diagnostics


def final_pipeline(
    output_path: str | Path = DEFAULT_OUTPUT_PATH,
    diagnostics_dir: str | Path = DEFAULT_DIAGNOSTICS_DIR,
) -> pd.DataFrame:
    """Build, audit, and save the final research panel."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    flights = flight_pipeline()
    flights = match_flights_exit(flights)
    flights = add_carrier_type(flights)
    write_diagnostics(flights, diagnostics_dir)

    temporary_path = output_path.with_name(f".{output_path.stem}.tmp.xlsx")
    flights.to_excel(temporary_path, index=False)
    temporary_path.replace(output_path)
    return flights


if __name__ == "__main__":
    final_pipeline()
