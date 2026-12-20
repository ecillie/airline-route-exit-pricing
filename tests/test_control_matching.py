from dataclasses import dataclass, field

import pandas as pd
import pytest

from airline_research.ulcc.config import ExitRules
from airline_research.ulcc.control_matching import (
    MATCH_FEATURES,
    MatchSettings,
    ProspectiveMatchSettings,
    _select_globally_balanced_controls,
    balance_diagnostics,
    build_stacked_panel,
    select_risk_set_controls,
)
from airline_research.ulcc.matching.domain import MatchingOptions


@dataclass(slots=True, kw_only=True, frozen=True)
class OptimizerRiskSetFixture:
    stack_id: str
    ranked: pd.DataFrame
    treated_feature: pd.Series = field(default_factory=pd.Series)
    eligible_features: pd.DataFrame = field(default_factory=pd.DataFrame)


@dataclass(slots=True, kw_only=True, frozen=True)
class ControlMatchScenario:
    carrier_market: pd.DataFrame
    panel: pd.DataFrame
    events: pd.DataFrame
    rules: ExitRules
    settings: MatchSettings


class TestControlMatching:
    def test_prospective_option_uses_independent_selection(self) -> None:
        settings = MatchingOptions(prospective_controls=True).match_settings

        assert settings.prospective_controls
        assert settings.balance_tolerance is None
        assert settings.max_control_reuse is None

    @pytest.fixture
    def control_match_scenario(self) -> ControlMatchScenario:
        quarters = pd.period_range("2021Q1", periods=14, freq="Q")
        carrier_rows = []
        for market, scale, control_stays in (
            ("AAA-BBB", 100.0, False),
            ("AAA-CCC", 105.0, True),
            ("AAA-DDD", 1000.0, True),
            ("AAA-EEE", 102.0, False),
        ):
            for quarter in quarters[:8]:
                carrier_rows.append(
                    {
                        "market": market,
                        "carrier": "F9",
                        "quarter": quarter,
                        "departures": scale,
                        "active": True,
                    }
                )
            if control_stays:
                for quarter in quarters[8:]:
                    carrier_rows.append(
                        {
                            "market": market,
                            "carrier": "F9",
                            "quarter": quarter,
                            "departures": scale,
                            "active": True,
                        }
                    )
            for quarter in quarters[8:]:
                carrier_rows.append(
                    {
                        "market": market,
                        "carrier": "AA",
                        "quarter": quarter,
                        "departures": scale,
                        "active": True,
                    }
                )
        carrier_market = pd.DataFrame(carrier_rows)

        panel_rows = []
        for market, scale in (
            ("AAA-BBB", 100.0),
            ("AAA-CCC", 105.0),
            ("AAA-DDD", 1000.0),
            ("AAA-EEE", 102.0),
        ):
            for quarter in quarters:
                panel_rows.append(
                    {
                        "market": market,
                        "quarter": quarter,
                        "departures": scale,
                        "seats": scale * 100,
                        "t100_passengers": scale * 80,
                        "route_distance": 500.0,
                        "average_fare": 150.0,
                        "active_carriers": 2.0,
                        "passenger_hhi": 0.6,
                    }
                )
        panel = pd.DataFrame(panel_rows)
        events = pd.DataFrame(
            [
                {
                    "event_id": "AAA-BBB_F9_2023Q1",
                    "market": "AAA-BBB",
                    "exiting_carrier": "F9",
                    "first_treated_quarter": "2023Q1",
                }
            ]
        )
        rules = ExitRules(
            min_pre_quarters=4,
            min_post_quarters=5,
            min_pre_departures=12,
            min_pre_active_quarters=3,
            max_gap_quarters=1,
            require_other_service_quarters=5,
        )
        settings = MatchSettings(
            controls_per_treated=1,
            pre_event_quarters=4,
            post_event_quarters=4,
            balance_tolerance=None,
        )
        return ControlMatchScenario(
            carrier_market=carrier_market,
            panel=panel,
            events=events,
            rules=rules,
            settings=settings,
        )

    def test_selects_closest_clean_same_carrier_control(
        self, control_match_scenario: ControlMatchScenario
    ) -> None:
        pairs, features, audit = select_risk_set_controls(
            control_match_scenario.carrier_market,
            control_match_scenario.panel,
            control_match_scenario.events,
            control_match_scenario.rules,
            control_match_scenario.settings,
        )

        assert len(pairs) == 1
        assert pairs.loc[0, "control_market"] == "AAA-CCC"
        assert pairs.loc[0, "pre_presence_quarters"] == 8
        assert pairs.loc[0, "absence_quarters"] == 6
        assert pairs.loc[0, "event_window_total_quarters"] == 9
        assert audit.loc[0, "eligible_controls"] == 2
        assert audit.loc[0, "minimum_eligible_distance"] >= 0
        assert audit.loc[0, "selected_control_markets"] == "AAA-CCC"
        assert "AAA-EEE" not in pairs["control_market"].tolist()
        assert not balance_diagnostics(features).empty
        assert {
            "pre_log_fare_level",
            "fare_change_m4_m3",
            "fare_change_m3_m2",
            "fare_change_m2_m1",
        }.issubset(features.columns)

    def test_stacked_panel_has_treated_and_control_weights(
        self, control_match_scenario: ControlMatchScenario
    ) -> None:
        pairs, _, _ = select_risk_set_controls(
            control_match_scenario.carrier_market,
            control_match_scenario.panel,
            control_match_scenario.events,
            control_match_scenario.rules,
            control_match_scenario.settings,
        )
        stacked = build_stacked_panel(
            control_match_scenario.panel, pairs, control_match_scenario.settings
        )

        assert len(stacked) == 18
        assert set(stacked["event_time"]) == set(range(-4, 5))
        assert stacked["market"].nunique() == 2
        assert stacked["comparison_weight"].eq(1.0).all()

    def test_prospective_match_keeps_prequalified_future_exit(
        self, control_match_scenario: ControlMatchScenario
    ) -> None:
        settings = ProspectiveMatchSettings(
            balance_tolerance=None,
            max_control_reuse=None,
        )
        panel = control_match_scenario.panel.loc[
            ~(
                control_match_scenario.panel["market"].eq("AAA-EEE")
                & control_match_scenario.panel["quarter"].ge(pd.Period("2023Q2"))
            )
        ]
        pairs, _, audit = select_risk_set_controls(
            control_match_scenario.carrier_market,
            panel,
            control_match_scenario.events,
            control_match_scenario.rules,
            settings,
        )
        stacked = build_stacked_panel(panel, pairs, settings)

        assert audit.loc[0, "eligible_controls"] == 3
        assert pairs.loc[0, "control_market"] == "AAA-EEE"
        assert (
            stacked.loc[stacked["is_treated_market"].eq(0), "event_window_is_complete"]
            .eq(0)
            .all()
        )

    @pytest.fixture
    def opposing_risk_sets(self) -> list[OptimizerRiskSetFixture]:
        def risk_set(stack_id: str) -> OptimizerRiskSetFixture:
            treated = pd.Series(
                {
                    "market": f"treated_{stack_id}",
                    **dict.fromkeys(MATCH_FEATURES, 0.0),
                }
            )
            candidates = pd.DataFrame(
                [
                    {
                        "market": f"positive_{stack_id}",
                        **dict.fromkeys(MATCH_FEATURES, 0.0),
                        "log_pre_departures": 1.0,
                        "match_distance": 1.0,
                    },
                    {
                        "market": f"negative_{stack_id}",
                        **dict.fromkeys(MATCH_FEATURES, 0.0),
                        "log_pre_departures": -1.0,
                        "match_distance": 1.1,
                    },
                ]
            )
            return OptimizerRiskSetFixture(
                stack_id=stack_id,
                treated_feature=treated,
                eligible_features=candidates,
                ranked=candidates,
            )

        return [risk_set("a"), risk_set("b")]

    def test_global_optimizer_balances_across_risk_sets(
        self, opposing_risk_sets: list[OptimizerRiskSetFixture]
    ) -> None:
        selected = _select_globally_balanced_controls(opposing_risk_sets, 0.05)
        markets = {frame.iloc[0]["market"] for frame in selected.values()}

        assert len(markets) == 2
        assert sum(market.startswith("positive") for market in markets) == 1
        assert sum(market.startswith("negative") for market in markets) == 1

    @pytest.fixture
    def independent_risk_set(self) -> OptimizerRiskSetFixture:
        features = pd.DataFrame(
            [
                {"market": market, "match_distance": distance}
                for market, distance in (("a", 1.0), ("b", 2.0), ("c", 3.0))
            ]
        )
        return OptimizerRiskSetFixture(stack_id="event", ranked=features)

    def test_independent_sensitivity_match_keeps_requested_control_count(
        self, independent_risk_set: OptimizerRiskSetFixture
    ) -> None:
        selected = _select_globally_balanced_controls(
            [independent_risk_set],
            None,
            controls_per_treated=2,
            max_control_reuse=None,
        )

        assert selected["event"]["market"].tolist() == ["a", "b"]

    @pytest.fixture
    def shared_control_risk_sets(self) -> list[OptimizerRiskSetFixture]:
        def risk_set(stack_id: str, alternative: str) -> OptimizerRiskSetFixture:
            candidates = pd.DataFrame(
                [
                    {"market": "shared", "match_distance": 1.0},
                    {"market": alternative, "match_distance": 1.1},
                ]
            )
            return OptimizerRiskSetFixture(stack_id=stack_id, ranked=candidates)

        return [risk_set("a", "only_a"), risk_set("b", "only_b")]

    def test_optimizer_can_prevent_control_reuse(
        self, shared_control_risk_sets: list[OptimizerRiskSetFixture]
    ) -> None:
        selected = _select_globally_balanced_controls(
            shared_control_risk_sets,
            None,
            max_control_reuse=1,
        )
        markets = [frame.iloc[0]["market"] for frame in selected.values()]

        assert markets.count("shared") == 1
        assert len(set(markets)) == 2
