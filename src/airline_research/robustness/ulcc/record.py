"""Run the ULCC robustness checks and record the run's manifest."""

import json
import logging
from typing import cast

from ...models.ulcc.event_study import estimate_drop_event_period, estimate_event_study
from ...models.ulcc.followup.run import used_prospective_controls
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
from .domain import RobustnessOptions
from .use_cases import RobustnessDependencies, run_robustness_checks

logger = logging.getLogger(__name__)


def run_and_record(
    options: RobustnessOptions,
) -> tuple[dict[str, object], str | None, list[Exception]]:
    """Run the checks in ``options``, then write and log the manifest of the run.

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
    logger.info("%s", json.dumps(manifest, indent=2, sort_keys=True))
    failed_checks = cast(dict[str, str], manifest["failed_checks"])
    if not failed_checks:
        return manifest, None, errors
    causes = "; ".join(f"{name} ({cause})" for name, cause in failed_checks.items())
    return manifest, f"Checks failed for {causes}", errors
