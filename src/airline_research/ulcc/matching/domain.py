"""Typed options for control matching."""

import argparse
from dataclasses import dataclass
from pathlib import Path

from ..config import ExitRules
from ..control_matching import MatchSettings, ProspectiveMatchSettings


@dataclass(slots=True, kw_only=True, frozen=True)
class MatchingOptions:
    input_dir: Path = Path("output/expanded_dataset")
    output_dir: Path = Path("output/expanded_dataset/control_matching")
    controls_per_treated: int = 1
    pre_event_quarters: int = 4
    post_event_quarters: int = 4
    max_distance: float | None = None
    balance_tolerance: float = 0.05
    disable_global_balance: bool = False
    max_control_reuse: int = 1
    allow_unlimited_control_reuse: bool = False
    prospective_controls: bool = False
    require_full_sample_presence: bool = False
    min_pre_quarters: int = 4
    min_post_quarters: int = 5
    min_pre_active_quarters: int = 4
    min_pre_departures: float = 12
    max_gap_quarters: int = 0
    require_other_service_quarters: int = 5

    @property
    def exit_rules(self) -> ExitRules:
        return ExitRules(
            min_pre_quarters=self.min_pre_quarters,
            min_post_quarters=self.min_post_quarters,
            min_pre_departures=self.min_pre_departures,
            min_pre_active_quarters=self.min_pre_active_quarters,
            max_gap_quarters=self.max_gap_quarters,
            require_other_service_quarters=self.require_other_service_quarters,
        )

    @property
    def match_settings(self) -> MatchSettings:
        balanced = (
            not self.prospective_controls
            and not self.disable_global_balance
            and self.controls_per_treated == 1
        )
        settings_type = (
            ProspectiveMatchSettings if self.prospective_controls else MatchSettings
        )
        return settings_type(
            controls_per_treated=self.controls_per_treated,
            pre_event_quarters=self.pre_event_quarters,
            post_event_quarters=self.post_event_quarters,
            max_distance=self.max_distance,
            balance_tolerance=self.balance_tolerance if balanced else None,
            max_control_reuse=(
                self.max_control_reuse
                if balanced and not self.allow_unlimited_control_reuse
                else None
            ),
            require_full_sample_presence=self.require_full_sample_presence,
        )


def matching_options_from_namespace(args: argparse.Namespace) -> MatchingOptions:
    return MatchingOptions(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        controls_per_treated=args.controls_per_treated,
        pre_event_quarters=args.pre_event_quarters,
        post_event_quarters=args.post_event_quarters,
        max_distance=args.max_distance,
        balance_tolerance=args.balance_tolerance,
        disable_global_balance=args.disable_global_balance,
        max_control_reuse=args.max_control_reuse,
        allow_unlimited_control_reuse=args.allow_unlimited_control_reuse,
        prospective_controls=args.prospective_controls,
        require_full_sample_presence=args.require_full_sample_presence,
        min_pre_quarters=args.min_pre_quarters,
        min_post_quarters=args.min_post_quarters,
        min_pre_active_quarters=args.min_pre_active_quarters,
        min_pre_departures=args.min_pre_departures,
        max_gap_quarters=args.max_gap_quarters,
        require_other_service_quarters=args.require_other_service_quarters,
    )
