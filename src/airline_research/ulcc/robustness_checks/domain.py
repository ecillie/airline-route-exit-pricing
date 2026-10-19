"""Typed options for selective robustness checks."""

import argparse
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from ..robustness import DEFAULT_OUTCOMES, EventStudySettings


class RobustnessCheck(StrEnum):
    PARALLEL_TRENDS = "parallel-trends"
    EVENT_STUDY = "event-study"
    SPILLOVER = "spillover"
    DROP_EVENT = "drop-event"
    SPECIFICATION_STABILITY = "specification-stability"
    ALL = "all"


@dataclass(slots=True, kw_only=True, frozen=True)
class RobustnessOptions:
    checks: tuple[RobustnessCheck, ...]
    outcomes: tuple[str, ...] = DEFAULT_OUTCOMES
    spillover_outcomes: tuple[str, ...] = (
        "log1p_spillover_t100_passengers",
        "log1p_spillover_departures",
        "log1p_spillover_seats",
        "log_spillover_average_fare",
    )
    min_event_time: int = -4
    max_event_time: int = 4
    reference_period: int = -1
    stacked_panel: Path = Path(
        "output/expanded_dataset/control_matching/stacked_event_study_panel.csv"
    )
    matched_pairs: Path = Path(
        "output/expanded_dataset/control_matching/matched_control_pairs.csv"
    )
    market_panel: Path = Path(
        "output/expanded_dataset/market_quarter_analysis_panel.csv"
    )
    output_dir: Path = Path("output/expanded_dataset/robustness_checks")

    @property
    def planned_checks(self) -> frozenset[RobustnessCheck]:
        if RobustnessCheck.ALL in self.checks:
            return frozenset(
                check for check in RobustnessCheck if check != RobustnessCheck.ALL
            )
        return frozenset(self.checks)

    @property
    def event_study_settings(self) -> EventStudySettings:
        return EventStudySettings(
            min_event_time=self.min_event_time,
            max_event_time=self.max_event_time,
            reference_period=self.reference_period,
        )


def robustness_options_from_namespace(args: argparse.Namespace) -> RobustnessOptions:
    return RobustnessOptions(
        checks=tuple(RobustnessCheck(check) for check in args.checks),
        outcomes=tuple(args.outcomes),
        spillover_outcomes=tuple(args.spillover_outcomes),
        min_event_time=args.min_event_time,
        max_event_time=args.max_event_time,
        reference_period=args.reference_period,
        stacked_panel=args.stacked_panel,
        matched_pairs=args.matched_pairs,
        market_panel=args.market_panel,
        output_dir=args.output_dir,
    )
