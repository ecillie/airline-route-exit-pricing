"""Injected calculation for the control-matching command."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..config import ExitRules
from ..control_matching import MatchSettings
from .domain import MatchingOptions


@dataclass(slots=True, kw_only=True, frozen=True)
class MatchingDependencies:
    read: Callable[[Path], tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]]
    select: Callable[
        [pd.DataFrame, pd.DataFrame, pd.DataFrame, ExitRules, MatchSettings],
        tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame],
    ]
    stack: Callable[[pd.DataFrame, pd.DataFrame, MatchSettings], pd.DataFrame]
    balance: Callable[[pd.DataFrame], pd.DataFrame]
    summarize: Callable[
        [
            pd.DataFrame,
            pd.DataFrame,
            pd.DataFrame,
            pd.DataFrame,
            ExitRules,
            MatchSettings,
        ],
        dict[str, object],
    ]


def run_matching_analysis(
    options: MatchingOptions, dependencies: MatchingDependencies
) -> tuple[
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
    dict[str, object],
]:
    rules = options.exit_rules
    settings = options.match_settings
    carrier_market, panel, events = dependencies.read(options.input_dir)
    pairs, features, audit = dependencies.select(
        carrier_market, panel, events, rules, settings
    )
    stacked = dependencies.stack(panel, pairs, settings)
    balance = dependencies.balance(features)
    summary = dependencies.summarize(pairs, stacked, balance, audit, rules, settings)
    return pairs, features, audit, stacked, balance, summary
