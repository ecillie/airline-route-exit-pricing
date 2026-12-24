"""Selective command-line runner for ULCC robustness checks."""

import argparse
import json

from ..models.ulcc.event_study import (
    DEFAULT_OUTCOMES,
    estimate_drop_event_period,
    estimate_event_study,
)
from ..models.ulcc.followup.run import used_prospective_controls
from ..util.paths import models_dir
from ..visualizations.robustness_figures import (
    plot_event_study,
    plot_specification_stability,
)
from .robustness import (
    build_spillover_panel,
    estimate_specification_stability,
    read_stacked_panel,
    require_input_tables,
    summarize_specification_stability,
)
from .robustness_checks.domain import RobustnessCheck, robustness_options_from_namespace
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
    parser.add_argument("--spillover-outcomes", nargs="+", default=list(SPILLOVER_OUTCOMES))
    parser.add_argument("--min-event-time", type=int, default=-4)
    parser.add_argument("--max-event-time", type=int, default=4)
    parser.add_argument("--reference-period", type=int, default=-1)
    return parser


def resolve_checks(requested: list[str]) -> set[str]:
    if "all" in requested:
        return set(CHECKS).difference({"all"})
    return set(requested)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    options = robustness_options_from_namespace(args, models_dir())
    inputs: set[str] = set()
    for check in options.planned_checks:
        if check == RobustnessCheck.SPILLOVER:
            inputs.update(("market_quarter_panel", "matched_control_pairs"))
        else:
            inputs.add("stacked_event_study_panel")
    require_input_tables(inputs, options.base_dir)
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
    manifest["prospective_controls"] = used_prospective_controls(options.base_dir)
    manifest_path = options.output_dir / "run_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0
