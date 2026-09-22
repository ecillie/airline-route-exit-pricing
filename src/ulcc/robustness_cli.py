"""Selective command-line runner for ULCC robustness checks."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from .robustness import (
    DEFAULT_OUTCOMES,
    EventStudySettings,
    build_spillover_panel,
    estimate_drop_event_period,
    estimate_event_study,
    estimate_specification_stability,
    plot_event_study,
    plot_specification_stability,
    read_stacked_panel,
    summarize_specification_stability,
)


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
    args = build_parser().parse_args(argv)
    settings = EventStudySettings(
        min_event_time=args.min_event_time,
        max_event_time=args.max_event_time,
        reference_period=args.reference_period,
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    planned = resolve_checks(args.checks)
    needs_direct_panel = bool(
        planned.intersection(
            {
                "parallel-trends",
                "event-study",
                "drop-event",
                "specification-stability",
            }
        )
    )
    direct_panel = read_stacked_panel(args.stacked_panel) if needs_direct_panel else None
    manifest: dict = {
        "checks": sorted(planned),
        "outcomes": args.outcomes,
        "spillover_outcomes": args.spillover_outcomes,
        "event_study_settings": settings.__dict__,
        "files": [],
    }

    if planned.intersection({"parallel-trends", "event-study"}):
        coefficient_tables = []
        parallel_tables = []
        for outcome in args.outcomes:
            coefficients, parallel, _ = estimate_event_study(
                direct_panel, outcome, settings
            )
            coefficient_tables.append(coefficients)
            parallel_tables.append(parallel)
            if "event-study" in planned:
                plot_path = args.output_dir / f"event_study_{outcome}.png"
                plot_event_study(
                    coefficients,
                    plot_path,
                    title=f"ULCC exit event study: {outcome}",
                )
                manifest["files"].append(str(plot_path))
        if "event-study" in planned:
            path = args.output_dir / "event_study_coefficients.csv"
            pd.concat(coefficient_tables, ignore_index=True).to_csv(path, index=False)
            manifest["files"].append(str(path))
        if "parallel-trends" in planned:
            path = args.output_dir / "parallel_trends_joint_tests.csv"
            pd.concat(parallel_tables, ignore_index=True).to_csv(path, index=False)
            manifest["files"].append(str(path))

    if "drop-event" in planned:
        tables = [
            estimate_drop_event_period(direct_panel, outcome, settings)
            for outcome in args.outcomes
        ]
        path = args.output_dir / "drop_event_period_comparison.csv"
        pd.concat(tables, ignore_index=True).to_csv(path, index=False)
        manifest["files"].append(str(path))

    if "specification-stability" in planned:
        stability_dir = args.output_dir / "specification_stability"
        stability_dir.mkdir(parents=True, exist_ok=True)
        stability_tables = []
        for outcome in args.outcomes:
            stability = estimate_specification_stability(
                direct_panel, outcome, settings
            )
            stability_tables.append(stability)
            table_path = (
                stability_dir / f"specification_stability_{outcome}.csv"
            )
            stability.to_csv(table_path, index=False)
            manifest["files"].append(str(table_path))
            plot_path = (
                stability_dir / f"specification_stability_{outcome}.png"
            )
            plot_specification_stability(
                stability,
                plot_path,
                title=f"ULCC exit specification stability: {outcome}",
            )
            manifest["files"].append(str(plot_path))
        summary_path = stability_dir / "specification_stability_summary.csv"
        summarize_specification_stability(
            pd.concat(stability_tables, ignore_index=True)
        ).to_csv(summary_path, index=False)
        manifest["files"].append(str(summary_path))

    if "spillover" in planned:
        spillover_panel = build_spillover_panel(
            args.market_panel, args.matched_pairs
        )
        panel_path = args.output_dir / "spillover_event_study_panel.csv"
        spillover_panel.assign(
            quarter=spillover_panel["quarter"].astype(str)
        ).to_csv(panel_path, index=False)
        manifest["files"].append(str(panel_path))
        coefficient_tables = []
        parallel_tables = []
        post_tables = []
        for outcome in args.spillover_outcomes:
            coefficients, parallel, _ = estimate_event_study(
                spillover_panel, outcome, settings
            )
            coefficient_tables.append(coefficients)
            parallel_tables.append(parallel)
            post_tables.append(
                estimate_drop_event_period(spillover_panel, outcome, settings)
            )
            plot_path = args.output_dir / f"spillover_event_study_{outcome}.png"
            plot_event_study(
                coefficients,
                plot_path,
                title=f"Neighbor-route spillover: {outcome}",
            )
            manifest["files"].append(str(plot_path))
        for filename, tables in (
            ("spillover_event_study_coefficients.csv", coefficient_tables),
            ("spillover_parallel_trends_tests.csv", parallel_tables),
            ("spillover_post_effects.csv", post_tables),
        ):
            path = args.output_dir / filename
            pd.concat(tables, ignore_index=True).to_csv(path, index=False)
            manifest["files"].append(str(path))

    manifest_path = args.output_dir / "run_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0
