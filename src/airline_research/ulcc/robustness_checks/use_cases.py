"""Injected orchestration for selected ULCC robustness checks."""

import os
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from ...models.ulcc.event_study import EventStudySettings
from ...util.parquet_tables import write_table
from .domain import RobustnessCheck, RobustnessOptions

type PlotRobustnessResult = Callable[..., None]


@dataclass(slots=True, frozen=True)
class RobustnessDependencies:
    read_stacked: Callable[[Path], pd.DataFrame]
    estimate_event: Callable[
        [pd.DataFrame, str, EventStudySettings],
        tuple[pd.DataFrame, pd.DataFrame, object],
    ]
    plot_event: PlotRobustnessResult
    estimate_drop_event: Callable[[pd.DataFrame, str, EventStudySettings], pd.DataFrame]
    estimate_stability: Callable[[pd.DataFrame, str, EventStudySettings], pd.DataFrame]
    summarize_stability: Callable[[pd.DataFrame], pd.DataFrame]
    plot_stability: PlotRobustnessResult
    build_spillover: Callable[[Path], pd.DataFrame]


def _write(frame: pd.DataFrame, folder: Path, table: str) -> str:
    return str(write_table(frame, folder.name, table, base_dir=folder.parent))


def _publish(staged: Path, destinations: dict[Path, Path]) -> str:
    staging = next(folder for folder in destinations if staged.is_relative_to(folder))
    target = destinations[staging] / staged.relative_to(staging)
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(staged, target)
    return str(target)


def run_robustness_checks(
    options: RobustnessOptions, dependencies: RobustnessDependencies
) -> dict[str, object]:
    """Run the planned checks, replacing result files only once all of them have succeeded."""
    options.output_dir.mkdir(parents=True, exist_ok=True)
    options.figures_dir.mkdir(parents=True, exist_ok=True)
    # Each folder stages inside itself, so that publishing never crosses filesystems.
    with (
        TemporaryDirectory(prefix=".staging-", dir=options.output_dir) as temp,
        TemporaryDirectory(prefix=".staging-", dir=options.figures_dir) as figure_temp,
    ):
        staging = Path(temp) / options.output_dir.name
        staging.mkdir()
        figure_staging = Path(figure_temp)
        destinations = {staging: options.output_dir, figure_staging: options.figures_dir}
        staged_files = _run_checks(options, dependencies, staging, figure_staging)
        files = [_publish(Path(file), destinations) for file in staged_files]

    return {
        "checks": sorted(options.planned_checks),
        "outcomes": list(options.outcomes),
        "spillover_outcomes": list(options.spillover_outcomes),
        "event_study_settings": asdict(options.event_study_settings),
        "files": files,
    }


def _run_checks(
    options: RobustnessOptions,
    dependencies: RobustnessDependencies,
    output_dir: Path,
    figures_dir: Path,
) -> list[str]:
    settings = options.event_study_settings
    planned = options.planned_checks
    needs_direct_panel = bool(
        planned.intersection(
            {
                RobustnessCheck.PARALLEL_TRENDS,
                RobustnessCheck.EVENT_STUDY,
                RobustnessCheck.DROP_EVENT,
                RobustnessCheck.SPECIFICATION_STABILITY,
            }
        )
    )
    direct_panel = (
        dependencies.read_stacked(options.base_dir) if needs_direct_panel else pd.DataFrame()
    )
    files: list[str] = []

    if planned.intersection({RobustnessCheck.PARALLEL_TRENDS, RobustnessCheck.EVENT_STUDY}):
        coefficient_tables = []
        parallel_tables = []
        for outcome in options.outcomes:
            coefficients, parallel, _ = dependencies.estimate_event(direct_panel, outcome, settings)
            coefficient_tables.append(coefficients)
            parallel_tables.append(parallel)
            if RobustnessCheck.EVENT_STUDY in planned:
                plot_path = figures_dir / f"event_study_{outcome}.png"
                dependencies.plot_event(
                    coefficients,
                    plot_path,
                    title=f"ULCC exit event study: {outcome}",
                )
                files.append(str(plot_path))
        if RobustnessCheck.EVENT_STUDY in planned:
            table = pd.concat(coefficient_tables, ignore_index=True)
            files.append(_write(table, output_dir, "event_study_coefficients"))
        if RobustnessCheck.PARALLEL_TRENDS in planned:
            table = pd.concat(parallel_tables, ignore_index=True)
            files.append(_write(table, output_dir, "parallel_trends_joint_tests"))

    if RobustnessCheck.DROP_EVENT in planned:
        tables = [
            dependencies.estimate_drop_event(direct_panel, outcome, settings)
            for outcome in options.outcomes
        ]
        table = pd.concat(tables, ignore_index=True)
        files.append(_write(table, output_dir, "drop_event_period_comparison"))

    if RobustnessCheck.SPECIFICATION_STABILITY in planned:
        stability_dir = output_dir / "specification_stability"
        stability_dir.mkdir(parents=True, exist_ok=True)
        stability_figures_dir = figures_dir / "specification_stability"
        stability_figures_dir.mkdir(parents=True, exist_ok=True)
        stability_tables = []
        for outcome in options.outcomes:
            stability = dependencies.estimate_stability(direct_panel, outcome, settings)
            stability_tables.append(stability)
            files.append(_write(stability, stability_dir, f"specification_stability_{outcome}"))
            plot_path = stability_figures_dir / f"specification_stability_{outcome}.png"
            dependencies.plot_stability(
                stability,
                plot_path,
                title=f"ULCC exit specification stability: {outcome}",
            )
            files.append(str(plot_path))
        summary = dependencies.summarize_stability(pd.concat(stability_tables, ignore_index=True))
        files.append(_write(summary, stability_dir, "specification_stability_summary"))

    if RobustnessCheck.SPILLOVER in planned:
        spillover_panel = dependencies.build_spillover(options.base_dir)
        files.append(_write(spillover_panel, output_dir, "spillover_event_study_panel"))
        coefficient_tables = []
        parallel_tables = []
        post_tables = []
        for outcome in options.spillover_outcomes:
            coefficients, parallel, _ = dependencies.estimate_event(
                spillover_panel, outcome, settings
            )
            coefficient_tables.append(coefficients)
            parallel_tables.append(parallel)
            post_tables.append(dependencies.estimate_drop_event(spillover_panel, outcome, settings))
            plot_path = figures_dir / f"spillover_event_study_{outcome}.png"
            dependencies.plot_event(
                coefficients,
                plot_path,
                title=f"Neighbor-route spillover: {outcome}",
            )
            files.append(str(plot_path))
        for name, tables in (
            ("spillover_event_study_coefficients", coefficient_tables),
            ("spillover_parallel_trends_tests", parallel_tables),
            ("spillover_post_effects", post_tables),
        ):
            table = pd.concat(tables, ignore_index=True)
            files.append(_write(table, output_dir, name))

    return files
