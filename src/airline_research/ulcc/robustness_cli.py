"""Selective command-line runner for ULCC robustness checks."""

import argparse
import json
from pathlib import Path

from .robustness import (
    DEFAULT_OUTCOMES,
    build_spillover_panel,
    estimate_drop_event_period,
    estimate_event_study,
    estimate_specification_stability,
    plot_event_study,
    plot_specification_stability,
    read_stacked_panel,
    summarize_specification_stability,
)
from .robustness import EventStudySettings as EventStudySettings
from .robustness_checks.domain import robustness_options_from_namespace
from .robustness_checks.use_cases import RobustnessDependencies, run_robustness_checks

CHECKS = (
    "parallel-trends",
    "event-study",
    "spillover",
    "drop-event",
    "specification-stability",
    "all",
)
SPILLOVER_OUTCOMES = (
    "log1p_spillover_t100_passengers",
    "log1p_spillover_departures",
    "log1p_spillover_seats",
    "log_spillover_average_fare",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run only explicitly selected ULCC robustness checks."
    )
    parser.add_argument("--checks", nargs="+", required=True, choices=CHECKS)
    parser.add_argument("--outcomes", nargs="+", default=list(DEFAULT_OUTCOMES))
    parser.add_argument(
        "--spillover-outcomes", nargs="+", default=list(SPILLOVER_OUTCOMES)
    )
    parser.add_argument("--min-event-time", type=int, default=-4)
    parser.add_argument("--max-event-time", type=int, default=4)
    parser.add_argument("--reference-period", type=int, default=-1)
    parser.add_argument(
        "--stacked-panel",
        type=Path,
        default=Path(
            "output/expanded_dataset/control_matching/stacked_event_study_panel.csv"
        ),
    )
    parser.add_argument(
        "--matched-pairs",
        type=Path,
        default=Path(
            "output/expanded_dataset/control_matching/matched_control_pairs.csv"
        ),
    )
    parser.add_argument(
        "--market-panel",
        type=Path,
        default=Path("output/expanded_dataset/market_quarter_analysis_panel.csv"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output/expanded_dataset/robustness_checks"),
    )
    return parser


def resolve_checks(requested: list[str]) -> set[str]:
    if "all" in requested:
        return set(CHECKS).difference({"all"})
    return set(requested)


def main(argv: list[str] | None = None) -> int:
    options = robustness_options_from_namespace(build_parser().parse_args(argv))
    dependencies = RobustnessDependencies(
        read_stacked=read_stacked_panel,
        estimate_event=estimate_event_study,
        plot_event=plot_event_study,
        estimate_drop_event=estimate_drop_event_period,
        estimate_stability=estimate_specification_stability,
        summarize_stability=summarize_specification_stability,
        plot_stability=plot_specification_stability,
        build_spillover=build_spillover_panel,
    )
    manifest = run_robustness_checks(options, dependencies)
    manifest_path = options.output_dir / "run_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0
