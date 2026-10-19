"""Compatibility entry points for quarterly ULCC analysis."""

import pandas as pd

from . import exit_detection, panel
from .config import ExitRules


def complete_ulcc_grid(
    carrier_market: pd.DataFrame, ulcc_codes: set[str]
) -> pd.DataFrame:
    return exit_detection.complete_ulcc_grid(carrier_market, ulcc_codes)


def _active_carrier_index(
    carrier_market: pd.DataFrame,
) -> dict[tuple[str, pd.Period], frozenset[str]]:
    return exit_detection.active_carrier_index(carrier_market)


def identify_exits(
    carrier_market: pd.DataFrame, ulcc_codes: set[str], rules: ExitRules
) -> pd.DataFrame:
    return exit_detection.identify_exits(carrier_market, ulcc_codes, rules)


def aggregate_market_operations(carrier_market: pd.DataFrame) -> pd.DataFrame:
    return panel.aggregate_market_operations(carrier_market)


def build_analysis_panel(
    operations: pd.DataFrame, fares: pd.DataFrame, events: pd.DataFrame
) -> pd.DataFrame:
    return panel.build_analysis_panel(operations, fares, events)
