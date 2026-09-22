"""Command-line entry point for risk-set control matching."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import ExitRules
from .control_matching import (
    MatchSettings,
    balance_diagnostics,
    build_stacked_panel,
    matching_summary,
    read_pipeline_outputs,
    select_risk_set_controls,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Automatically match ULCC-exit markets to contemporaneous at-risk "
            "control markets and build a stacked event-study panel."
        )
    )
    parser.add_argument(
        "--input-dir", type=Path, default=Path("output/expanded_dataset")
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output/expanded_dataset/control_matching"),
    )
    parser.add_argument("--controls-per-treated", type=int, default=1)
    parser.add_argument(
        "--pre-event-quarters",
        "--pre-periods",
        dest="pre_event_quarters",
        type=int,
        default=4,
        help="Consecutive quarters before event quarter (default: 4).",
    )
    parser.add_argument(
        "--post-event-quarters",
        "--post-periods",
        dest="post_event_quarters",
        type=int,
        default=4,
        help="Consecutive quarters after event quarter (default: 4).",
    )
    parser.add_argument(
        "--max-distance",
        type=float,
        help="Optional standardized-distance caliper; omitted by default.",
    )
    parser.add_argument(
        "--balance-tolerance",
        type=float,
        default=0.05,
        help=(
            "Maximum absolute standardized mean difference imposed during "
            "global one-to-one matching (default: 0.05)."
        ),
    )
    parser.add_argument(
        "--disable-global-balance",
        action="store_true",
        help="Use independent nearest matches without aggregate constraints.",
    )
    parser.add_argument(
        "--max-control-reuse",
        type=int,
        default=1,
        help="Maximum events assigned the same control market (default: 1).",
    )
    parser.add_argument(
        "--allow-unlimited-control-reuse",
        action="store_true",
        help="Do not constrain reuse of a control market across events.",
    )
    parser.add_argument("--min-pre-quarters", type=int, default=4)
    parser.add_argument("--min-post-quarters", type=int, default=5)
    parser.add_argument("--min-pre-active-quarters", type=int, default=4)
    parser.add_argument("--min-pre-departures", type=float, default=12)
    parser.add_argument("--max-gap-quarters", type=int, default=0)
    parser.add_argument("--require-other-service-quarters", type=int, default=5)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    rules = ExitRules(
        min_pre_quarters=args.min_pre_quarters,
        min_post_quarters=args.min_post_quarters,
        min_pre_departures=args.min_pre_departures,
        min_pre_active_quarters=args.min_pre_active_quarters,
        max_gap_quarters=args.max_gap_quarters,
        require_other_service_quarters=args.require_other_service_quarters,
    )
    settings = MatchSettings(
        controls_per_treated=args.controls_per_treated,
        pre_event_quarters=args.pre_event_quarters,
        post_event_quarters=args.post_event_quarters,
        max_distance=args.max_distance,
        balance_tolerance=(
            None
            if args.disable_global_balance or args.controls_per_treated != 1
            else args.balance_tolerance
        ),
        max_control_reuse=(
            None
            if args.disable_global_balance
            or args.allow_unlimited_control_reuse
            or args.controls_per_treated != 1
            else args.max_control_reuse
        ),
    )
    carrier_market, panel, events = read_pipeline_outputs(args.input_dir)
    pairs, features, audit = select_risk_set_controls(
        carrier_market, panel, events, rules, settings
    )
    stacked = build_stacked_panel(panel, pairs, settings)
    balance = balance_diagnostics(features)
    summary = matching_summary(pairs, stacked, balance, audit, rules, settings)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    pairs.to_csv(args.output_dir / "matched_control_pairs.csv", index=False)
    audit.to_csv(args.output_dir / "matching_audit.csv", index=False)
    features.to_csv(args.output_dir / "matching_features.csv", index=False)
    balance.to_csv(args.output_dir / "covariate_balance.csv", index=False)
    if not stacked.empty:
        stacked.assign(quarter=stacked["quarter"].astype(str)).to_csv(
            args.output_dir / "stacked_event_study_panel.csv", index=False
        )
    else:
        stacked.to_csv(args.output_dir / "stacked_event_study_panel.csv", index=False)
    (args.output_dir / "diagnostics.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    print(f"\nWrote control-matching outputs to {args.output_dir.resolve()}")
    return 0
