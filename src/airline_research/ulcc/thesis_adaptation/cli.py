"""Run thesis-style checks on the fixed selected ULCC comparison."""

import argparse
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ..robustness import EventStudySettings, estimate_event_study
from .domain import ThesisAdaptationOptions
from .services import (
    build_airport_demand_cells,
    build_fare_analysis_cells,
    build_fare_trends,
    estimate_adjacent_post_effect,
    estimate_buildup,
    summarize_airport_trends,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run thesis checks on fixed prospective ULCC controls."
    )
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--followup-dir", type=Path, required=True)
    parser.add_argument("--risk-set-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    options = ThesisAdaptationOptions(
        input_dir=args.input_dir,
        followup_dir=args.followup_dir,
        risk_set_dir=args.risk_set_dir,
        output_dir=args.output_dir,
    )
    if options.output_dir.exists():
        raise ValueError(f"Output directory already exists: {options.output_dir}")
    chosen = pd.read_csv(options.followup_dir / "preselected_controls.csv")
    censoring = pd.read_csv(options.followup_dir / "control_censoring.csv")
    audit = pd.read_csv(options.followup_dir / "cell_audit.csv")
    fare_panel = pd.read_csv(
        options.followup_dir / "complete_cells_log_average_fare.csv"
    )
    passenger_panel = pd.read_csv(
        options.followup_dir / "complete_cells_log1p_t100_passengers.csv"
    )
    pairs = pd.read_csv(options.risk_set_dir / "matched_control_pairs.csv")
    market_panel = pd.read_csv(
        options.input_dir / "market_quarter_analysis_panel.csv",
        low_memory=False,
    )[
        [
            "market",
            "airport_1",
            "airport_2",
            "quarter",
            "t100_passengers",
            "seats",
        ]
    ]
    if chosen["stack_id"].nunique() != 87:
        raise ValueError("The selected follow-up directory does not contain 87 exits.")
    if (
        len(fare_panel)
        != 2 * audit.loc[audit["outcome"].eq("log_average_fare"), "complete"].sum()
    ):
        raise ValueError(
            "Fare panel and censoring audit have different complete cells."
        )
    fare_cells = build_fare_analysis_cells(
        fare_panel, chosen, censoring, pairs, market_panel
    )
    if len(fare_cells) != 741:
        raise ValueError("The selected follow-up fare sample changed from 741 cells.")
    airport_cells = build_airport_demand_cells(
        passenger_panel, chosen, censoring, pairs, market_panel
    )
    fare_event, fare_leads, _ = estimate_event_study(
        fare_panel.assign(quarter=pd.PeriodIndex(fare_panel["quarter"], freq="Q")),
        "log_average_fare",
        EventStudySettings(),
    )
    options.output_dir.mkdir(parents=True)
    fare_cells.to_csv(options.output_dir / "fare_analysis_cells.csv", index=False)
    build_fare_trends(fare_cells).to_csv(
        options.output_dir / "fare_trends.csv", index=False
    )
    fare_event.to_csv(options.output_dir / "fare_event_study.csv", index=False)
    fare_leads.to_csv(options.output_dir / "fare_joint_leads.csv", index=False)
    pd.concat(
        [
            estimate_buildup(fare_cells, drop_event=False),
            estimate_buildup(fare_cells, drop_event=True),
        ],
        ignore_index=True,
    ).to_csv(options.output_dir / "fare_buildup.csv", index=False)
    airport_cells.to_csv(options.output_dir / "airport_demand_cells.csv", index=False)
    summarize_airport_trends(airport_cells).to_csv(
        options.output_dir / "airport_demand_trends.csv", index=False
    )
    estimate_adjacent_post_effect(airport_cells).to_csv(
        options.output_dir / "adjacent_route_post_effect.csv", index=False
    )
    pd.read_csv(options.followup_dir / "event_time_counts.csv").to_csv(
        options.output_dir / "selected_sample_event_time_counts.csv", index=False
    )
    print(
        f"Selected 87 exits, {chosen['market'].nunique()} distinct controls, "
        f"{len(fare_cells)} fare cells, {len(airport_cells)} demand cells."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
