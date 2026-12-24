"""Command-line orchestration for the quarterly ULCC-exit pipeline."""

import argparse
import json
from pathlib import Path

from ..cleaning.ulcc import DEFAULT_FARE_MAX, DEFAULT_FARE_MIN
from ..models.ulcc import (
    ULCC_DEFAULT,
    aggregate_market_operations,
    build_analysis_panel,
    identify_exits,
)
from ..models.ulcc import ExitRules as ExitRules
from .data import load_db1b_aggregated, load_t100_aggregated
from .domain import quarterly_options_from_namespace
from .download import download_inputs as download_inputs
from .download import download_inputs_with_options
from .reporting import diagnostics, write_outputs
from .use_cases import QuarterlyExitDependencies, run_quarterly_exit_analysis


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Create an expanded, staggered-DiD-ready ULCC exit dataset."
    )
    parser.add_argument(
        "--t100",
        nargs="+",
        default=["data/raw/t100"],
        help="T-100 files or directories (default: data/raw/t100).",
    )
    parser.add_argument(
        "--db1b",
        nargs="+",
        default=["data/raw/db1b"],
        help="DB1B Market files or directories (default: data/raw/db1b).",
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Download missing official BTS files before building the panel.",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("output/expanded_dataset"))
    parser.add_argument(
        "--ulcc",
        nargs="+",
        default=list(ULCC_DEFAULT),
        help="Two-character carrier codes treated as ULCCs (default: F9 NK G4).",
    )
    parser.add_argument("--start-quarter", help="Optional first quarter, e.g. 2019Q1.")
    parser.add_argument("--end-quarter", help="Optional last quarter, e.g. 2025Q4.")
    parser.add_argument("--min-pre-quarters", type=int, default=4)
    parser.add_argument("--min-post-quarters", type=int, default=5)
    parser.add_argument(
        "--min-pre-active-quarters",
        type=int,
        default=4,
        help="Required active quarters within the pre-exit window.",
    )
    parser.add_argument(
        "--min-pre-departures",
        type=float,
        default=12,
        help="Minimum total departures during the pre-exit window.",
    )
    parser.add_argument(
        "--max-gap-quarters",
        type=int,
        default=0,
        help="Maximum inactive quarters allowed inside the pre-exit window.",
    )
    parser.add_argument(
        "--require-other-service-quarters",
        type=int,
        default=5,
        help="Post-exit quarters in which another carrier must serve the market.",
    )
    parser.add_argument("--fare-min", type=float, default=DEFAULT_FARE_MIN)
    parser.add_argument("--fare-max", type=float, default=DEFAULT_FARE_MAX)
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    options = quarterly_options_from_namespace(args)
    dependencies = QuarterlyExitDependencies(
        download=download_inputs_with_options,
        load_t100=load_t100_aggregated,
        load_db1b=load_db1b_aggregated,
        identify=identify_exits,
        aggregate_operations=aggregate_market_operations,
        build_panel=build_analysis_panel,
        diagnostics=diagnostics,
    )
    carrier_market, events, panel, summary = run_quarterly_exit_analysis(options, dependencies)
    write_outputs(options.output_dir, carrier_market, events, panel, summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    print(f"\nWrote outputs to {options.output_dir.resolve()}")
    return 0
