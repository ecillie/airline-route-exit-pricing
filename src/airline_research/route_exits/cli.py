"""Command-line orchestration for monthly airline route-exit analysis."""

import argparse
from pathlib import Path

import pandas as pd

from ..models.route_exits import run_exit_model
from ..util.parquet_tables import read_table
from ..util.paths import outputs_dir
from ..visualizations.route_exits.report_text import TextReportOptions
from ..visualizations.route_exits.reporting import write_excel_tables, write_text_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Find scheduled passenger airlines that left a nonstop domestic "
            "airport-pair route for at least 12 consecutive months."
        )
    )
    parser.add_argument(
        "--carrier-level",
        choices=("marketing", "operator"),
        default="marketing",
        help=("Define exits for the branded marketing carrier (default) or the physical operator."),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=outputs_dir() / "airline_route_exits.txt",
        help="Destination text file.",
    )
    parser.add_argument(
        "--excel-output",
        type=Path,
        default=outputs_dir() / "route_exit_summary_tables.xlsx",
        help="Destination Excel workbook containing airline and airport tables.",
    )
    parser.add_argument(
        "--min-absence-months",
        type=int,
        default=12,
        help="Consecutive inactive months required for an exit (default: 12).",
    )
    parser.add_argument(
        "--min-active-months-before-exit",
        type=int,
        default=12,
        help="Active months required in the 12 months before exit (default: 12).",
    )
    parser.add_argument(
        "--min-performed-flights-before-exit",
        type=float,
        default=10,
        help="Minimum performed flights during the 12 months before exit.",
    )
    parser.add_argument(
        "--require-competing-airline-at-exit",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Require another airline on the exact route in the exit-start month.",
    )
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def _run_model(args: argparse.Namespace) -> tuple[Path, pd.DataFrame]:
    """Run the exit model on the cleaned tables and return its events table and the events."""
    (path,) = run_exit_model(
        carrier_level=args.carrier_level,
        min_absence_months=args.min_absence_months,
        min_active_months_before_exit=args.min_active_months_before_exit,
        min_performed_flights_before_exit=args.min_performed_flights_before_exit,
        require_competing_airline_at_exit=args.require_competing_airline_at_exit,
    ).values()
    return path, read_table(path.parent.name, path.stem, base_dir=path.parent.parent)


def run_analysis(argv: list[str] | None = None):
    _, events = _run_model(parse_args(argv))
    return events


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    events_path, events = _run_model(args)
    options = TextReportOptions(
        carrier_level=args.carrier_level,
        min_absence_months=args.min_absence_months,
        min_active_months_before_exit=args.min_active_months_before_exit,
        min_performed_flights_before_exit=args.min_performed_flights_before_exit,
        require_competing_airline_at_exit=args.require_competing_airline_at_exit,
    )
    write_text_report(events, args.output, options=options)
    write_excel_tables(events, args.excel_output)
    print(f"Wrote {len(events):,} qualifying exit episodes to {args.output.resolve()}")
    print(f"Wrote Excel summary tables to {args.excel_output.resolve()}")
    print(f"Wrote exit events to {events_path.resolve()}")
    return 0
