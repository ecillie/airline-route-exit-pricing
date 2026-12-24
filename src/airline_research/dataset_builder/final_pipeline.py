"""Build the research-ready flight, exit, and carrier-type panel."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..cleaning.flights import MERGE_KEYS, flight_pipeline
from ..util.paths import default_project_root, resolve_legacy_default_path
from .assign_carrier_category import add_carrier_type
from .commands.domain import (
    FinalBuildOptions,
    default_diagnostics_dir,
    default_final_output_path,
    default_raw_data_dir,
)
from .commands.use_cases import (
    FinalBuildDependencies,
    run_final_build,
)
from .identify_exits import match_flights_exit

PROJECT_ROOT = Path(__file__).absolute().parents[3]
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "outputs" / "initial_flights.xlsx"
DEFAULT_DIAGNOSTICS_DIR = PROJECT_ROOT / "outputs" / "dataset_builder"
EXIT_SOURCE_NOTE = (
    "Exits come from data/cleaned/route_exits, not from --raw-data-dir "
    "(refresh it with uv run python -m airline_research.cleaning.run_all --only route_exits)."
)
# Excel's sheet limit, header row included.
EXCEL_MAX_ROWS = 1_048_576


def default_score_path(root: Path) -> Path:
    return root / "data" / "models" / "business_model" / "carrier_spectrum_scores.parquet"


def _coverage_table(flights: pd.DataFrame, group_columns: list[str]) -> pd.DataFrame:
    audit = flights.copy()
    audit["db1b_matched_in_coverage"] = audit["db1b_matched"] * audit["db1b_in_coverage"]
    audit["affected_with_fare"] = audit["affected"] * audit["db1b_matched"]
    table = audit.groupby(group_columns, as_index=False, observed=True).agg(
        observations=("route", "size"),
        t100_matched_rows=("t100_matched", "sum"),
        db1b_coverage_rows=("db1b_in_coverage", "sum"),
        db1b_matched_rows=("db1b_matched_in_coverage", "sum"),
        affected_rows=("affected", "sum"),
        affected_rows_with_fare=("affected_with_fare", "sum"),
    )
    table["t100_match_rate"] = table["t100_matched_rows"] / table["observations"]
    table["db1b_match_rate_in_coverage"] = table["db1b_matched_rows"] / table[
        "db1b_coverage_rows"
    ].replace(0, pd.NA)
    return table


def _write_coverage_workbook(path: Path, sheets: dict[str, pd.DataFrame]) -> None:
    for name, table in sheets.items():
        if len(table) >= EXCEL_MAX_ROWS:
            raise ValueError(
                f"Sheet {name} has {len(table)} rows; an Excel sheet holds "
                f"{EXCEL_MAX_ROWS - 1} below the header"
            )

    temporary_path = path.with_name(f".{path.stem}.tmp.xlsx")
    with pd.ExcelWriter(temporary_path) as writer:
        for name, table in sheets.items():
            table.to_excel(writer, sheet_name=name, index=False)
    temporary_path.replace(path)


def write_diagnostics(
    flights: pd.DataFrame,
    diagnostics_dir: str | Path = DEFAULT_DIAGNOSTICS_DIR,
) -> dict[str, object]:
    diagnostics_dir = resolve_legacy_default_path(
        diagnostics_dir, DEFAULT_DIAGNOSTICS_DIR, "outputs", "dataset_builder"
    )
    diagnostics_dir.mkdir(parents=True, exist_ok=True)

    by_carrier = _coverage_table(flights, ["carrier"])
    by_quarter = _coverage_table(flights, ["year", "quarter"])
    affected = flights.loc[flights["affected"].eq(1)].copy()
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
            columns=pd.Index(
                available_event_keys
                + [
                    "first_affected_quarter",
                    "last_affected_quarter",
                    "affected_observations",
                    "affected_departures",
                    "affected_db1b_passengers",
                ]
            )
        )
    else:
        event_summary = affected.groupby(
            available_event_keys,
            as_index=False,
            dropna=False,
            observed=True,
        ).agg(
            first_affected_quarter=("year_quarter", "min"),
            last_affected_quarter=("year_quarter", "max"),
            affected_observations=("route", "size"),
            affected_departures=("departures", "sum"),
            affected_db1b_passengers=("db1b_passengers", "sum"),
        )
    _write_coverage_workbook(
        diagnostics_dir / "coverage_diagnostics.xlsx",
        {
            "merge_coverage_by_carrier": by_carrier,
            "merge_coverage_by_quarter": by_quarter,
            "affected_observations": affected,
            "affected_event_summary": event_summary,
        },
    )

    duplicate_keys = int(flights.duplicated(list(MERGE_KEYS)).sum())
    periods = pd.PeriodIndex(
        flights["year"].astype(int).astype(str) + "Q" + flights["quarter"].astype(int).astype(str),
        freq="Q",
    )
    db1b_coverage_rows = int(flights["db1b_in_coverage"].sum())
    db1b_matched_in_coverage = int(
        (flights["db1b_matched"].eq(1) & flights["db1b_in_coverage"].eq(1)).sum()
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
            db1b_matched_in_coverage / db1b_coverage_rows if db1b_coverage_rows else None
        ),
        "structural_db1b_missing_rows_after_2025q2": int(flights["db1b_in_coverage"].eq(0).sum()),
        "affected_rows": int(flights["affected"].sum()),
        "affected_events": int(len(event_summary)),
        "unclassified_carrier_rows": int(flights["is_carrier_type_classified"].eq(0).sum()),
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
    return final_pipeline_with_options(
        FinalBuildOptions(
            output_path=resolve_legacy_default_path(
                output_path, DEFAULT_OUTPUT_PATH, "outputs", "initial_flights.xlsx"
            ),
            diagnostics_dir=resolve_legacy_default_path(
                diagnostics_dir, DEFAULT_DIAGNOSTICS_DIR, "outputs", "dataset_builder"
            ),
        )
    )


def final_pipeline_with_options(options: FinalBuildOptions) -> pd.DataFrame:
    output_path = options.output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)

    flights = flight_pipeline(options.raw_data_dir)
    print(EXIT_SOURCE_NOTE)
    flights = match_flights_exit(flights)
    flights = add_carrier_type(flights, score_path=options.score_path)
    write_diagnostics(flights, options.diagnostics_dir)

    temporary_path = output_path.with_name(f".{output_path.stem}.tmp.xlsx")
    flights.to_excel(temporary_path, index=False)
    temporary_path.replace(output_path)
    return flights


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build the final research panel")
    parser.add_argument(
        "--raw-data-dir",
        type=Path,
        default=default_raw_data_dir(),
        help=f"Raw data folder; applies to flights only. {EXIT_SOURCE_NOTE}",
    )
    parser.add_argument(
        "--score-path",
        type=Path,
        default=default_score_path(default_project_root()),
    )
    parser.add_argument("--output-path", type=Path, default=default_final_output_path())
    parser.add_argument("--diagnostics-dir", type=Path, default=default_diagnostics_dir())
    return parser


@dataclass(slots=True, frozen=True)
class FinalPanelBuilder:
    raw_data_dir: Path
    score_path: Path

    def __call__(self, output_path: str | Path, diagnostics_dir: str | Path) -> pd.DataFrame:
        return final_pipeline_with_options(
            FinalBuildOptions(
                raw_data_dir=self.raw_data_dir,
                score_path=self.score_path,
                output_path=Path(output_path),
                diagnostics_dir=Path(diagnostics_dir),
            )
        )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    options = FinalBuildOptions(
        raw_data_dir=args.raw_data_dir,
        score_path=args.score_path,
        output_path=args.output_path,
        diagnostics_dir=args.diagnostics_dir,
    )
    build = (
        final_pipeline
        if options.raw_data_dir == PROJECT_ROOT / "data" / "raw"
        and options.score_path == default_score_path(PROJECT_ROOT)
        else FinalPanelBuilder(
            raw_data_dir=options.raw_data_dir,
            score_path=options.score_path,
        )
    )
    run_final_build(
        options,
        FinalBuildDependencies(build=build),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
