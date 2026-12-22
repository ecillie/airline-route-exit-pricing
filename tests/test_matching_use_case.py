from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from airline_research.ulcc.config import ExitRules
from airline_research.ulcc.control_matching import MatchSettings
from airline_research.ulcc.matching.domain import MatchingOptions
from airline_research.ulcc.matching.use_cases import (
    MatchingDependencies,
    run_matching_analysis,
)


@pytest.fixture
def matching_dependencies() -> MatchingDependencies:
    carrier_market = pd.DataFrame({"market": ["AAA-BBB"]})
    panel = pd.DataFrame({"market": ["AAA-BBB"]})
    events = pd.DataFrame({"event_id": ["AAA-BBB_F9_2023Q1"]})
    pairs = pd.DataFrame({"control_market": ["AAA-CCC"]})
    features = pd.DataFrame({"fare_missing": [0]})
    audit = pd.DataFrame({"eligible_controls": [1]})
    stacked = pd.DataFrame({"event_time": [0]})
    balance = pd.DataFrame({"feature": ["fare_missing"]})

    def read(input_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        assert input_dir == MatchingOptions().input_dir
        return carrier_market, panel, events

    def select(
        actual_carrier: pd.DataFrame,
        actual_panel: pd.DataFrame,
        actual_events: pd.DataFrame,
        rules: ExitRules,
        settings: MatchSettings,
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        assert actual_carrier is carrier_market
        assert actual_panel is panel
        assert actual_events is events
        assert rules.min_pre_quarters == 4
        assert settings.balance_tolerance is None
        return pairs, features, audit

    def stack(
        actual_panel: pd.DataFrame, actual_pairs: pd.DataFrame, settings: MatchSettings
    ) -> pd.DataFrame:
        assert actual_panel is panel
        assert actual_pairs is pairs
        assert settings.max_control_reuse is None
        return stacked

    def diagnose(actual_features: pd.DataFrame) -> pd.DataFrame:
        assert actual_features is features
        return balance

    def summarize(
        actual_pairs: pd.DataFrame,
        actual_stacked: pd.DataFrame,
        actual_balance: pd.DataFrame,
        actual_audit: pd.DataFrame,
        rules: ExitRules,
        settings: MatchSettings,
    ) -> dict[str, object]:
        assert actual_pairs is pairs
        assert actual_stacked is stacked
        assert actual_balance is balance
        assert actual_audit is audit
        assert rules.min_post_quarters == 5
        assert settings.controls_per_treated == 1
        return {"matched": 1}

    return MatchingDependencies(
        read=read,
        select=select,
        stack=stack,
        balance=diagnose,
        summarize=summarize,
    )


def test_matching_use_case_accepts_typed_options(
    matching_dependencies: MatchingDependencies,
) -> None:
    options = MatchingOptions(disable_global_balance=True)
    *frames, summary = run_matching_analysis(options, matching_dependencies)
    assert len(frames) == 5
    assert summary == {"matched": 1}


@pytest.mark.parametrize(
    ("changes", "expected_balance", "expected_reuse"),
    [
        pytest.param({}, 0.05, 1, id="default"),
        pytest.param({"controls_per_treated": 2}, None, None, id="multiple"),
        pytest.param({"disable_global_balance": True}, None, None, id="independent"),
        pytest.param({"allow_unlimited_control_reuse": True}, 0.05, None, id="unlimited"),
    ],
)
def test_matching_options_preserve_cli_setting_rules(
    changes: dict[str, Any], expected_balance: float | None, expected_reuse: int | None
) -> None:
    options = replace(MatchingOptions(), **changes)
    assert options.match_settings.balance_tolerance == expected_balance
    assert options.match_settings.max_control_reuse == expected_reuse
