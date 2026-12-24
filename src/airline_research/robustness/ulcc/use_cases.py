"""Injected orchestration for selected ULCC robustness checks."""

import os
import shutil
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from ...models.ulcc.event_study import EventStudySettings
from ...util.parquet_tables import write_table
from .domain import RobustnessCheck, RobustnessOptions

type PlotRobustnessResult = Callable[..., None]
# One check's run: writes its files under the two folders given and returns their paths.
type _RunCheck = Callable[[RobustnessOptions, RobustnessDependencies, Path, Path], list[str]]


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
    require_inputs: Callable[[Iterable[str], Path], None] = lambda tables, base_dir: None


def _write(frame: pd.DataFrame, folder: Path, table: str) -> str:
    return str(write_table(frame, folder.name, table, base_dir=folder.parent))


def _publish(staged_files: list[Path], destinations: dict[Path, Path]) -> list[str]:
    """Move one check's files into place; if any move raises, undo the ones already made."""
    replaced: list[tuple[Path, Path | None]] = []
    try:
        for staged in staged_files:
            staging = next(folder for folder in destinations if staged.is_relative_to(folder))
            target = destinations[staging] / staged.relative_to(staging)
            target.parent.mkdir(parents=True, exist_ok=True)
            previous = None
            if target.exists():
                previous = staged.with_name(f"{staged.name}.previous")
                shutil.copy2(target, previous)
            os.replace(staged, target)
            replaced.append((target, previous))
    except Exception:
        for target, previous in replaced:
            if previous is None:
                target.unlink()
            else:
                os.replace(previous, target)
        raise
    return [str(target) for target, _ in replaced]


def run_robustness_checks(
    options: RobustnessOptions,
    dependencies: RobustnessDependencies,
    errors: list[Exception] | None = None,
) -> dict[str, object]:
    """Run each planned check on its own and return the manifest of the run.

    A check replaces its result files only once all of it has succeeded. A check that fails
    leaves its earlier files as they were and does not stop the others: ``failed_checks``
    maps its name to the error on one line, and ``files`` lists only what this run wrote.
    The exceptions themselves are appended to ``errors`` when it is given.
    """
    settings = options.event_study_settings
    options.output_dir.mkdir(parents=True, exist_ok=True)
    options.figures_dir.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    failed_checks: dict[str, str] = {}
    for check, (inputs, run) in _CHECKS.items():
        if check not in options.planned_checks:
            continue
        try:
            dependencies.require_inputs(inputs, options.base_dir)
            files.extend(_run_and_publish(run, options, dependencies))
        except Exception as error:
            if errors is not None:
                errors.append(error)
            failed_checks[check.value] = f"{type(error).__name__}: {' '.join(str(error).split())}"

    return {
        "checks": sorted(options.planned_checks),
        "outcomes": list(options.outcomes),
        "spillover_outcomes": list(options.spillover_outcomes),
        "event_study_settings": asdict(settings),
        "files": files,
        "failed_checks": failed_checks,
    }


def _run_and_publish(
    run: _RunCheck,
    options: RobustnessOptions,
    dependencies: RobustnessDependencies,
) -> list[str]:
    """Run one check in staging folders, then move its files into place and return their paths."""
    # Each folder stages inside itself, so that publishing never crosses filesystems.
    with (
        TemporaryDirectory(prefix=".staging-", dir=options.output_dir) as temp,
        TemporaryDirectory(prefix=".staging-", dir=options.figures_dir) as figure_temp,
    ):
        staging = Path(temp) / options.output_dir.name
        staging.mkdir()
        figure_staging = Path(figure_temp)
        destinations = {staging: options.output_dir, figure_staging: options.figures_dir}
        staged_files = run(options, dependencies, staging, figure_staging)
        return _publish([Path(file) for file in staged_files], destinations)


def _run_parallel_trends(
    options: RobustnessOptions,
    dependencies: RobustnessDependencies,
    output_dir: Path,
    figures_dir: Path,
) -> list[str]:
    panel = dependencies.read_stacked(options.base_dir)
    tables = []
    for outcome in options.outcomes:
        _, parallel, _ = dependencies.estimate_event(panel, outcome, options.event_study_settings)
        tables.append(parallel)
    table = pd.concat(tables, ignore_index=True)
    return [_write(table, output_dir, "parallel_trends_joint_tests")]


def _run_event_study(
    options: RobustnessOptions,
    dependencies: RobustnessDependencies,
    output_dir: Path,
    figures_dir: Path,
) -> list[str]:
    panel = dependencies.read_stacked(options.base_dir)
    files: list[str] = []
    tables = []
    for outcome in options.outcomes:
        coefficients, _, _ = dependencies.estimate_event(
            panel, outcome, options.event_study_settings
        )
        tables.append(coefficients)
        plot_path = figures_dir / f"event_study_{outcome}.png"
        dependencies.plot_event(coefficients, plot_path, title=f"ULCC exit event study: {outcome}")
        files.append(str(plot_path))
    table = pd.concat(tables, ignore_index=True)
    files.append(_write(table, output_dir, "event_study_coefficients"))
    return files


def _run_drop_event(
    options: RobustnessOptions,
    dependencies: RobustnessDependencies,
    output_dir: Path,
    figures_dir: Path,
) -> list[str]:
    panel = dependencies.read_stacked(options.base_dir)
    tables = [
        dependencies.estimate_drop_event(panel, outcome, options.event_study_settings)
        for outcome in options.outcomes
    ]
    table = pd.concat(tables, ignore_index=True)
    return [_write(table, output_dir, "drop_event_period_comparison")]


def _run_specification_stability(
    options: RobustnessOptions,
    dependencies: RobustnessDependencies,
    output_dir: Path,
    figures_dir: Path,
) -> list[str]:
    panel = dependencies.read_stacked(options.base_dir)
    files: list[str] = []
    stability_dir = output_dir / "specification_stability"
    stability_dir.mkdir(parents=True, exist_ok=True)
    stability_figures_dir = figures_dir / "specification_stability"
    stability_figures_dir.mkdir(parents=True, exist_ok=True)
    stability_tables = []
    for outcome in options.outcomes:
        stability = dependencies.estimate_stability(panel, outcome, options.event_study_settings)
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
    return files


def _run_spillover(
    options: RobustnessOptions,
    dependencies: RobustnessDependencies,
    output_dir: Path,
    figures_dir: Path,
) -> list[str]:
    settings = options.event_study_settings
    spillover_panel = dependencies.build_spillover(options.base_dir)
    files = [_write(spillover_panel, output_dir, "spillover_event_study_panel")]
    coefficient_tables = []
    parallel_tables = []
    post_tables = []
    for outcome in options.spillover_outcomes:
        coefficients, parallel, _ = dependencies.estimate_event(spillover_panel, outcome, settings)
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


# Each check's input tables and run function, in the order they run.
_STACKED = ("stacked_event_study_panel",)
_CHECKS: dict[RobustnessCheck, tuple[tuple[str, ...], _RunCheck]] = {
    RobustnessCheck.PARALLEL_TRENDS: (_STACKED, _run_parallel_trends),
    RobustnessCheck.EVENT_STUDY: (_STACKED, _run_event_study),
    RobustnessCheck.DROP_EVENT: (_STACKED, _run_drop_event),
    RobustnessCheck.SPECIFICATION_STABILITY: (_STACKED, _run_specification_stability),
    RobustnessCheck.SPILLOVER: (
        ("market_quarter_panel", "matched_control_pairs"),
        _run_spillover,
    ),
}
