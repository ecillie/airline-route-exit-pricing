import unittest

import pandas as pd

from src.ulcc.config import ExitRules
from src.ulcc.control_matching import (
    MATCH_FEATURES,
    MatchSettings,
    _select_globally_balanced_controls,
    balance_diagnostics,
    build_stacked_panel,
    select_risk_set_controls,
)


class ControlMatchingTests(unittest.TestCase):
    def setUp(self) -> None:
        # Eight observed presence quarters followed by six absence quarters.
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
        self.carrier_market = pd.DataFrame(carrier_rows)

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
        self.panel = pd.DataFrame(panel_rows)
        self.events = pd.DataFrame(
            [
                {
                    "event_id": "AAA-BBB_F9_2023Q1",
                    "market": "AAA-BBB",
                    "exiting_carrier": "F9",
                    "first_treated_quarter": "2023Q1",
                }
            ]
        )
        self.rules = ExitRules(
            min_pre_quarters=4,
            min_post_quarters=5,
            min_pre_departures=12,
            min_pre_active_quarters=3,
            max_gap_quarters=1,
            require_other_service_quarters=5,
        )
        self.settings = MatchSettings(
            controls_per_treated=1,
            pre_event_quarters=4,
            post_event_quarters=4,
            balance_tolerance=None,
        )

    def test_selects_closest_clean_same_carrier_control(self) -> None:
        pairs, features, audit = select_risk_set_controls(
            self.carrier_market,
            self.panel,
            self.events,
            self.rules,
            self.settings,
        )

        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs.loc[0, "control_market"], "AAA-CCC")
        self.assertEqual(pairs.loc[0, "pre_presence_quarters"], 8)
        self.assertEqual(pairs.loc[0, "absence_quarters"], 6)
        self.assertEqual(pairs.loc[0, "event_window_total_quarters"], 9)
        self.assertEqual(audit.loc[0, "eligible_controls"], 2)
        self.assertGreaterEqual(audit.loc[0, "minimum_eligible_distance"], 0)
        self.assertEqual(audit.loc[0, "selected_control_markets"], "AAA-CCC")
        self.assertNotIn("AAA-EEE", pairs["control_market"].tolist())
        self.assertFalse(balance_diagnostics(features).empty)
        self.assertTrue(
            {
                "pre_log_fare_level",
                "fare_change_m4_m3",
                "fare_change_m3_m2",
                "fare_change_m2_m1",
            }.issubset(features.columns)
        )

    def test_stacked_panel_has_treated_and_control_weights(self) -> None:
        pairs, _, _ = select_risk_set_controls(
            self.carrier_market,
            self.panel,
            self.events,
            self.rules,
            self.settings,
        )
        stacked = build_stacked_panel(self.panel, pairs, self.settings)

        self.assertEqual(len(stacked), 18)
        self.assertEqual(set(stacked["event_time"]), set(range(-4, 5)))
        self.assertEqual(stacked["market"].nunique(), 2)
        self.assertTrue(stacked["comparison_weight"].eq(1.0).all())

    def test_global_optimizer_balances_across_risk_sets(self) -> None:
        def risk_set(stack_id: str) -> dict:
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
            return {
                "stack_id": stack_id,
                "treated_feature": treated,
                "eligible_features": candidates,
                "ranked": candidates,
            }

        selected = _select_globally_balanced_controls(
            [risk_set("a"), risk_set("b")], 0.05
        )
        markets = {frame.iloc[0]["market"] for frame in selected.values()}

        self.assertEqual(len(markets), 2)
        self.assertEqual(
            sum(market.startswith("positive") for market in markets), 1
        )
        self.assertEqual(
            sum(market.startswith("negative") for market in markets), 1
        )

    def test_independent_sensitivity_match_keeps_requested_control_count(self) -> None:
        features = pd.DataFrame(
            [
                {"market": market, "match_distance": distance}
                for market, distance in (("a", 1.0), ("b", 2.0), ("c", 3.0))
            ]
        )
        selected = _select_globally_balanced_controls(
            [{"stack_id": "event", "ranked": features}],
            None,
            controls_per_treated=2,
            max_control_reuse=None,
        )

        self.assertEqual(selected["event"]["market"].tolist(), ["a", "b"])

    def test_optimizer_can_prevent_control_reuse(self) -> None:
        def risk_set(stack_id: str, alternative: str) -> dict:
            candidates = pd.DataFrame(
                [
                    {"market": "shared", "match_distance": 1.0},
                    {"market": alternative, "match_distance": 1.1},
                ]
            )
            return {"stack_id": stack_id, "ranked": candidates}

        selected = _select_globally_balanced_controls(
            [risk_set("a", "only_a"), risk_set("b", "only_b")],
            None,
            max_control_reuse=1,
        )
        markets = [frame.iloc[0]["market"] for frame in selected.values()]

        self.assertEqual(markets.count("shared"), 1)
        self.assertEqual(len(set(markets)), 2)


if __name__ == "__main__":
    unittest.main()
