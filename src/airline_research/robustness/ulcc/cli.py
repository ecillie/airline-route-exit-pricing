"""Selective command-line runner for ULCC robustness checks."""

import argparse
import json
import sys
from typing import cast

from ...models.ulcc.event_study import (
    DEFAULT_OUTCOMES,
    estimate_drop_event_period,
    estimate_event_study,
)
from ...models.ulcc.followup.run import used_prospective_controls
from ...util.paths import models_dir
from ...visualizations.robustness_figures import (
    plot_event_study,
    plot_specification_stability,
)
from .checks import (
    build_spillover_panel,
    estimate_specification_stability,
    read_stacked_panel,
    require_input_tables,
    summarize_specification_stability,
)
from .domain import RobustnessOptions, robustness_options_from_namespace
from .use_cases import RobustnessDependencies, run_robustness_checks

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


def run_and_record(
    options: RobustnessOptions,
) -> tuple[dict[str, object], str | None, list[Exception]]:
    """Run the checks in ``options``, then write and print the manifest of the run.

    Returns the manifest, a message naming the failed checks or None when all succeeded, and
    the failed checks' exceptions. An earlier run's manifest is removed before the checks
    start, so that a run stopped midway leaves none behind.
    """
    dependencies = RobustnessDependencies(
        read_stacked=read_stacked_panel,
        estimate_event=estimate_event_study,
        plot_event=plot_event_study,
        estimate_drop_event=estimate_drop_event_period,
        estimate_stability=estimate_specification_stability,
        summarize_stability=summarize_specification_stability,
        plot_stability=plot_specification_stability,
        build_spillover=build_spillover_panel,
        require_inputs=require_input_tables,
    )
    manifest_path = options.output_dir / "run_manifest.json"
    manifest_path.unlink(missing_ok=True)
    errors: list[Exception] = []
    manifest = run_robustness_checks(options, dependencies, errors)
    manifest["prospective_controls"] = used_prospective_controls(options.base_dir)
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    failed_checks = cast(dict[str, str], manifest["failed_checks"])
    if not failed_checks:
        return manifest, None, errors
    causes = "; ".join(f"{name} ({cause})" for name, cause in failed_checks.items())
    return manifest, f"Checks failed for {causes}", errors


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    options = robustness_options_from_namespace(args, models_dir())
    _, failure, _ = run_and_record(options)
    if failure:
        print(f"error: {failure}", file=sys.stderr)
        return 2
    return 0
