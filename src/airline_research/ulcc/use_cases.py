"""Injected orchestration for the quarterly ULCC-exit calculation."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import pandas as pd

from .config import ExitRules
from .domain import QuarterlyExitOptions
from .policy import QuarterlyExitPolicy


@dataclass(slots=True, kw_only=True, frozen=True)
class QuarterlyExitDependencies:
    download: Callable[[QuarterlyExitOptions], None]
    load_t100: Callable[
        [Sequence[str], str | None, str | None], tuple[pd.DataFrame, int]
    ]
    load_db1b: Callable[
        [Sequence[str], str | None, str | None, float, float], tuple[pd.DataFrame, int]
    ]
    identify: Callable[[pd.DataFrame, set[str], ExitRules], pd.DataFrame]
    aggregate_operations: Callable[[pd.DataFrame], pd.DataFrame]
    build_panel: Callable[[pd.DataFrame, pd.DataFrame, pd.DataFrame], pd.DataFrame]
    diagnostics: Callable[
        [int, int, pd.DataFrame, pd.DataFrame, ExitRules, set[str]], dict[str, object]
    ]


def run_quarterly_exit_analysis(
    options: QuarterlyExitOptions, dependencies: QuarterlyExitDependencies
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, object]]:
    if violation := QuarterlyExitPolicy(options=options).find_violation():
        raise violation
    if options.download:
        dependencies.download(options)
    carrier_market, t100_row_count = dependencies.load_t100(
        options.t100, options.start_quarter, options.end_quarter
    )
    fares, db1b_row_count = dependencies.load_db1b(
        options.db1b,
        options.start_quarter,
        options.end_quarter,
        options.fare_min,
        options.fare_max,
    )
    rules = options.exit_rules
    ulcc_codes = {code.strip().upper() for code in options.ulcc}
    events = dependencies.identify(carrier_market, ulcc_codes, rules)
    operations = dependencies.aggregate_operations(carrier_market)
    panel = dependencies.build_panel(operations, fares, events)
    summary = dependencies.diagnostics(
        t100_row_count, db1b_row_count, events, panel, rules, ulcc_codes
    )
    return carrier_market, events, panel, summary
