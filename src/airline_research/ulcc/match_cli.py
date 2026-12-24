"""Command-line entry point for risk-set control matching."""

import argparse
import json
from pathlib import Path

import pandas as pd

from ..models.ulcc.matching import (
    balance_diagnostics,
    build_stacked_panel,
    matching_summary,
    select_risk_set_controls,
)
from .matching.domain import matching_options_from_namespace
from .matching.use_cases import MatchingDependencies, run_matching_analysis


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Automatically match ULCC-exit markets to contemporaneous at-risk "
            "control markets and build a stacked event-study panel."
        )
    )
    parser.add_argument("--input-dir", type=Path, default=Path("output/expanded_dataset"))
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
    parser.add_argument(
        "--prospective-controls",
        action="store_true",
        help="Select controls from pre-exit information without future-service filters.",
    )
    parser.add_argument(
        "--require-full-sample-presence",
        action="store_true",
        help="Require the exiting ULCC active on a control in every sample quarter.",
    )
    parser.add_argument("--min-pre-quarters", type=int, default=4)
    parser.add_argument("--min-post-quarters", type=int, default=5)
    parser.add_argument("--min-pre-active-quarters", type=int, default=4)
    parser.add_argument("--min-pre-departures", type=float, default=12)
    parser.add_argument("--max-gap-quarters", type=int, default=0)
    parser.add_argument("--require-other-service-quarters", type=int, default=5)
    return parser


def read_pipeline_outputs(
    input_dir: Path,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    carrier_path = input_dir / "t100_carrier_market_quarter.csv"
    panel_path = input_dir / "market_quarter_analysis_panel.csv"
    events_path = input_dir / "ulcc_exit_events.csv"
    missing = [path for path in (carrier_path, panel_path, events_path) if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "Missing required pipeline output(s): " + ", ".join(map(str, missing))
        )
    carrier_market = pd.read_csv(carrier_path, low_memory=False)
    panel = pd.read_csv(panel_path, low_memory=False)
    events = pd.read_csv(events_path)
    return carrier_market, panel, events


def main(argv: list[str] | None = None) -> int:
    options = matching_options_from_namespace(build_parser().parse_args(argv))
    dependencies = MatchingDependencies(
        read=read_pipeline_outputs,
        select=select_risk_set_controls,
        stack=build_stacked_panel,
        balance=balance_diagnostics,
        summarize=matching_summary,
    )
    pairs, features, audit, stacked, balance, summary = run_matching_analysis(options, dependencies)

    options.output_dir.mkdir(parents=True, exist_ok=True)
    pairs.to_csv(options.output_dir / "matched_control_pairs.csv", index=False)
    audit.to_csv(options.output_dir / "matching_audit.csv", index=False)
    features.to_csv(options.output_dir / "matching_features.csv", index=False)
    balance.to_csv(options.output_dir / "covariate_balance.csv", index=False)
    if not stacked.empty:
        stacked.assign(quarter=stacked["quarter"].astype(str)).to_csv(
            options.output_dir / "stacked_event_study_panel.csv", index=False
        )
    else:
        stacked.to_csv(options.output_dir / "stacked_event_study_panel.csv", index=False)
    (options.output_dir / "diagnostics.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    print(f"\nWrote control-matching outputs to {options.output_dir.resolve()}")
    return 0
