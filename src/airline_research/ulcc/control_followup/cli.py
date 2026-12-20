"""Run the prospective weighted-control and censoring sensitivity."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from ..robustness import (
    EventStudySettings,
    estimate_drop_event_period,
    estimate_event_study,
)
from .censoring import build_followup_cells, summarize_event_time_cells
from .domain import CensorMode, FollowupOptions
from .weighting import select_followup_controls


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Select pre-exit weighted ULCC controls and censor later exits."
    )
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--risk-set-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--distance-penalty", type=float, default=0.10)
    parser.add_argument("--concentration-penalty", type=float, default=0.05)
    parser.add_argument("--running-penalty", type=float, default=20.0)
    parser.add_argument("--candidate-count", type=int, default=25)
    parser.add_argument("--control-count", type=int, default=5)
    parser.add_argument("--disable-sequential-calibration", action="store_true")
    parser.add_argument("--censor-after-inactive-quarters", type=int, default=1)
    parser.add_argument(
        "--censor-mode",
        choices=list(CensorMode),
        default=CensorMode.RENORMALIZED,
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    options = FollowupOptions(
        input_dir=args.input_dir,
        risk_set_dir=args.risk_set_dir,
        output_dir=args.output_dir,
        distance_penalty=args.distance_penalty,
        concentration_penalty=args.concentration_penalty,
        running_penalty=args.running_penalty,
        candidate_count=args.candidate_count,
        control_count=args.control_count,
        sequential_calibration=not args.disable_sequential_calibration,
        censor_after_inactive_quarters=args.censor_after_inactive_quarters,
        censor_mode=CensorMode(args.censor_mode),
    )
    if options.output_dir.exists():
        parser.error(f"Output directory already exists: {options.output_dir}")
    if options.candidate_count < options.control_count or options.control_count < 1:
        parser.error("Candidate count must be at least the positive control count.")
    if options.censor_after_inactive_quarters not in {1, 2}:
        parser.error("Censoring requires one or two consecutive inactive quarters.")
    if (
        min(
            options.distance_penalty,
            options.concentration_penalty,
            options.running_penalty,
        )
        < 0
    ):
        parser.error("Weight penalties must be nonnegative.")

    features = pd.read_csv(options.risk_set_dir / "matching_features.csv")
    pairs = pd.read_csv(options.risk_set_dir / "matched_control_pairs.csv")
    carrier_market = pd.read_csv(options.input_dir / "t100_carrier_market_quarter.csv")[
        ["market", "carrier", "quarter", "active"]
    ]
    market_panel = pd.read_csv(options.input_dir / "market_quarter_analysis_panel.csv")[
        ["market", "quarter", "average_fare", "t100_passengers", "departures"]
    ]
    chosen, balance = select_followup_controls(features, pairs, options)
    pseudo, audit, censoring = build_followup_cells(
        chosen, pairs, carrier_market, market_panel, options
    )
    event_time_counts = summarize_event_time_cells(audit)
    coefficients: list[pd.DataFrame] = []
    leads: list[pd.DataFrame] = []
    post_effects: list[pd.DataFrame] = []
    for outcome, panel in pseudo.items():
        coefficient, lead, _ = estimate_event_study(
            panel, outcome, EventStudySettings()
        )
        coefficients.append(coefficient)
        leads.append(lead)
        post_effects.append(
            estimate_drop_event_period(panel, outcome, EventStudySettings())
        )

    options.output_dir.mkdir(parents=True)
    chosen.to_csv(options.output_dir / "preselected_controls.csv", index=False)
    balance.to_csv(options.output_dir / "covariate_balance.csv", index=False)
    censoring.to_csv(options.output_dir / "control_censoring.csv", index=False)
    audit.to_csv(options.output_dir / "cell_audit.csv", index=False)
    event_time_counts.to_csv(options.output_dir / "event_time_counts.csv", index=False)
    pd.concat(coefficients, ignore_index=True).to_csv(
        options.output_dir / "event_study_coefficients.csv", index=False
    )
    pd.concat(leads, ignore_index=True).to_csv(
        options.output_dir / "parallel_trends_joint_tests.csv", index=False
    )
    pd.concat(post_effects, ignore_index=True).to_csv(
        options.output_dir / "drop_event_period_comparison.csv", index=False
    )
    for outcome, panel in pseudo.items():
        panel.assign(quarter=panel["quarter"].astype(str)).to_csv(
            options.output_dir / f"complete_cells_{outcome}.csv", index=False
        )
    critical = {
        "log_pre_passengers",
        "log_pre_departures",
        "pre_log_fare_level",
        "fare_change_m4_m3",
        "fare_change_m3_m2",
        "fare_change_m2_m1",
    }
    summary = {
        "options": {
            **asdict(options),
            "input_dir": str(options.input_dir),
            "risk_set_dir": str(options.risk_set_dir),
            "output_dir": str(options.output_dir),
        },
        "selected_events": int(chosen["stack_id"].nunique()),
        "control_assignments": int(len(chosen)),
        "unique_control_markets": int(chosen["market"].nunique()),
        "maximum_control_reuse": int(chosen["market"].value_counts().max()),
        "mean_match_distance": float(chosen["match_distance"].mean()),
        "maximum_match_distance": float(chosen["match_distance"].max()),
        "maximum_absolute_screened_smd": float(
            balance.loc[
                balance["feature"].isin(critical), "abs_smd_after_matching"
            ].max()
        ),
        "maximum_absolute_smd": float(balance["abs_smd_after_matching"].max()),
    }
    (options.output_dir / "diagnostics.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
