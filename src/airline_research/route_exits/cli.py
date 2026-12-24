"""Command-line orchestration for monthly airline route-exit analysis."""

import argparse
from pathlib import Path

from ..cleaning.route_exits import (
    DEFAULT_DIRECTIONAL,
    DEFAULT_MIN_ACTIVE_DEPARTURES,
    DEFAULT_SERVICE_CLASSES,
)
from .domain import options_from_namespace
from .reporting import write_excel_tables, write_text_report_with_options
from .use_cases import run_monthly_exit_analysis


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Find scheduled passenger airlines that left a nonstop domestic "
            "airport-pair route for at least 12 consecutive months."
        )
    )
    parser.add_argument(
        "--t100",
        nargs="+",
        default=["data/raw/t100"],
        help="T-100 Segment files or directories (default: data/raw/t100).",
    )
    parser.add_argument(
        "--carrier-level",
        choices=("marketing", "operator"),
        default="marketing",
        help=("Define exits for the branded marketing carrier (default) or the physical operator."),
    )
    parser.add_argument(
        "--marketing-data",
        type=Path,
        default=Path("data/raw/on_time"),
        help="Folder for BTS Marketing Carrier On-Time extracts.",
    )
    parser.add_argument(
        "--download-marketing-data",
        action="store_true",
        help="Download missing minimal marketing-carrier extracts from BTS.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("output/airline_route_exits.txt"),
        help="Destination text file.",
    )
    parser.add_argument(
        "--excel-output",
        type=Path,
        default=Path("output/route_exit_summary_tables.xlsx"),
        help="Destination Excel workbook containing airline and airport tables.",
    )
    parser.add_argument(
        "--min-absence-months",
        type=int,
        default=12,
        help="Consecutive inactive months required for an exit (default: 12).",
    )
    parser.add_argument(
        "--min-active-departures",
        type=float,
        default=DEFAULT_MIN_ACTIVE_DEPARTURES,
        help="Performed departures required for an active route-month.",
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
    parser.add_argument(
        "--service-classes",
        nargs="+",
        default=list(DEFAULT_SERVICE_CLASSES),
        help="T-100 service classes to include (default: F).",
    )
    parser.add_argument(
        "--all-service-classes",
        action="store_true",
        help="Include nonscheduled, cargo-only, and other service classes.",
    )
    parser.add_argument(
        "--directional",
        action="store_true",
        default=DEFAULT_DIRECTIONAL,
        help="Treat A-to-B and B-to-A as different routes.",
    )
    parser.add_argument("--start-month", help="Optional first month in YYYY-MM format.")
    parser.add_argument("--end-month", help="Optional last month in YYYY-MM format.")
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def run_analysis(argv: list[str] | None = None):
    args = parse_args(argv)
    events, _ = run_monthly_exit_analysis(options_from_namespace(args))
    return events


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    options = options_from_namespace(args)
    events, rows_read = run_monthly_exit_analysis(options)
    write_text_report_with_options(events, options.output, options=options, rows_read=rows_read)
    write_excel_tables(events, options.excel_output)
    print(f"Wrote {len(events):,} qualifying exit episodes to {options.output.resolve()}")
    print(f"Wrote Excel summary tables to {options.excel_output.resolve()}")
    return 0
