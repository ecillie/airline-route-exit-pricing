"""Injected orchestration for selected ULCC robustness checks."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

import pandas as pd

from ..robustness import EventStudySettings
from .domain import RobustnessCheck, RobustnessOptions


@runtime_checkable
class PlotRobustnessResult(Protocol):
    def __call__(self, frame: pd.DataFrame, path: Path, /, *, title: str) -> None: ...


@dataclass(slots=True, kw_only=True, frozen=True)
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
    build_spillover: Callable[[Path, Path], pd.DataFrame]


def run_robustness_checks(
    options: RobustnessOptions, dependencies: RobustnessDependencies
) -> dict[str, object]:
    settings = options.event_study_settings
    options.output_dir.mkdir(parents=True, exist_ok=True)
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
        dependencies.read_stacked(options.stacked_panel)
        if needs_direct_panel
        else pd.DataFrame()
    )
    files: list[str] = []

    if planned.intersection(
        {RobustnessCheck.PARALLEL_TRENDS, RobustnessCheck.EVENT_STUDY}
    ):
        coefficient_tables = []
        parallel_tables = []
        for outcome in options.outcomes:
            coefficients, parallel, _ = dependencies.estimate_event(
                direct_panel, outcome, settings
            )
            coefficient_tables.append(coefficients)
            parallel_tables.append(parallel)
            if RobustnessCheck.EVENT_STUDY in planned:
                plot_path = options.output_dir / f"event_study_{outcome}.png"
                dependencies.plot_event(
                    coefficients,
                    plot_path,
                    title=f"ULCC exit event study: {outcome}",
                )
                files.append(str(plot_path))
        if RobustnessCheck.EVENT_STUDY in planned:
            path = options.output_dir / "event_study_coefficients.csv"
            pd.concat(coefficient_tables, ignore_index=True).to_csv(path, index=False)
            files.append(str(path))
        if RobustnessCheck.PARALLEL_TRENDS in planned:
            path = options.output_dir / "parallel_trends_joint_tests.csv"
            pd.concat(parallel_tables, ignore_index=True).to_csv(path, index=False)
            files.append(str(path))

    if RobustnessCheck.DROP_EVENT in planned:
        tables = [
            dependencies.estimate_drop_event(direct_panel, outcome, settings)
            for outcome in options.outcomes
        ]
        path = options.output_dir / "drop_event_period_comparison.csv"
        pd.concat(tables, ignore_index=True).to_csv(path, index=False)
        files.append(str(path))

    if RobustnessCheck.SPECIFICATION_STABILITY in planned:
        stability_dir = options.output_dir / "specification_stability"
        stability_dir.mkdir(parents=True, exist_ok=True)
        stability_tables = []
        for outcome in options.outcomes:
            stability = dependencies.estimate_stability(direct_panel, outcome, settings)
            stability_tables.append(stability)
            table_path = stability_dir / f"specification_stability_{outcome}.csv"
            stability.to_csv(table_path, index=False)
            files.append(str(table_path))
            plot_path = stability_dir / f"specification_stability_{outcome}.png"
            dependencies.plot_stability(
                stability,
                plot_path,
                title=f"ULCC exit specification stability: {outcome}",
            )
            files.append(str(plot_path))
        summary_path = stability_dir / "specification_stability_summary.csv"
        dependencies.summarize_stability(
            pd.concat(stability_tables, ignore_index=True)
        ).to_csv(summary_path, index=False)
        files.append(str(summary_path))

    if RobustnessCheck.SPILLOVER in planned:
        spillover_panel = dependencies.build_spillover(
            options.market_panel, options.matched_pairs
        )
        panel_path = options.output_dir / "spillover_event_study_panel.csv"
        spillover_panel.assign(quarter=spillover_panel["quarter"].astype(str)).to_csv(
            panel_path, index=False
        )
        files.append(str(panel_path))
        coefficient_tables = []
        parallel_tables = []
        post_tables = []
        for outcome in options.spillover_outcomes:
            coefficients, parallel, _ = dependencies.estimate_event(
                spillover_panel, outcome, settings
            )
            coefficient_tables.append(coefficients)
            parallel_tables.append(parallel)
            post_tables.append(
                dependencies.estimate_drop_event(spillover_panel, outcome, settings)
            )
            plot_path = options.output_dir / f"spillover_event_study_{outcome}.png"
            dependencies.plot_event(
                coefficients,
                plot_path,
                title=f"Neighbor-route spillover: {outcome}",
            )
            files.append(str(plot_path))
        for filename, tables in (
            ("spillover_event_study_coefficients.csv", coefficient_tables),
            ("spillover_parallel_trends_tests.csv", parallel_tables),
            ("spillover_post_effects.csv", post_tables),
        ):
            path = options.output_dir / filename
            pd.concat(tables, ignore_index=True).to_csv(path, index=False)
            files.append(str(path))

    return {
        "checks": sorted(planned),
        "outcomes": list(options.outcomes),
        "spillover_outcomes": list(options.spillover_outcomes),
        "event_study_settings": asdict(settings),
        "files": files,
    }
