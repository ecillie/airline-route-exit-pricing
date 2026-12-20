from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd
import pytest

from airline_research.ulcc.control_followup.censoring import (
    build_followup_cells,
    first_inactive_quarter,
    summarize_event_time_cells,
)
from airline_research.ulcc.control_followup.domain import CensorMode, FollowupOptions
from airline_research.ulcc.control_followup.weighting import fit_simplex_weights


@dataclass(slots=True, kw_only=True, frozen=True)
class FollowupScenario:
    chosen: pd.DataFrame
    pairs: pd.DataFrame
    carrier_market: pd.DataFrame
    market_panel: pd.DataFrame
    options: FollowupOptions


class TestControlFollowup:
    @pytest.fixture
    def options(self) -> FollowupOptions:
        return FollowupOptions(
            input_dir=Path("input"),
            risk_set_dir=Path("risk"),
            output_dir=Path("output"),
            distance_penalty=0,
            concentration_penalty=0,
            running_penalty=0,
        )

    @pytest.fixture
    def followup_scenario(self, options: FollowupOptions) -> FollowupScenario:
        quarters = pd.period_range("2022Q1", periods=9, freq="Q")
        chosen = pd.DataFrame(
            [
                {"stack_id": "event", "market": "CONTROL-A", "match_weight": 0.5},
                {"stack_id": "event", "market": "CONTROL-B", "match_weight": 0.5},
            ]
        )
        pairs = pd.DataFrame(
            [
                {
                    "stack_id": "event",
                    "treated_market": "TREATED",
                    "treatment_cohort": "2023Q1",
                    "exiting_carrier": "F9",
                }
            ]
        )
        carrier_market = pd.DataFrame(
            [
                {
                    "market": market,
                    "carrier": "F9",
                    "quarter": str(quarter),
                    "active": True,
                }
                for market in ("CONTROL-A", "CONTROL-B")
                for quarter in quarters
                if market == "CONTROL-B" or quarter < pd.Period("2023Q1")
            ]
        )
        market_panel = pd.DataFrame(
            [
                {
                    "market": market,
                    "quarter": str(quarter),
                    "average_fare": fare,
                    "t100_passengers": 100.0,
                    "departures": 10.0,
                }
                for market, fare in (
                    ("TREATED", 200.0),
                    ("CONTROL-A", 100.0),
                    ("CONTROL-B", 150.0),
                )
                for quarter in quarters
            ]
        )
        return FollowupScenario(
            chosen=chosen,
            pairs=pairs,
            carrier_market=carrier_market,
            market_panel=market_panel,
            options=options,
        )

    def test_weights_recover_convex_pretreatment_target(
        self, options: FollowupOptions
    ) -> None:
        weights = fit_simplex_weights(
            candidates=np.array([[0.0], [2.0]]),
            treated=np.array([1.0]),
            priorities=np.array([1.0]),
            squared_distances=np.array([0.0, 0.0]),
            running_gap=np.array([0.0]),
            running_priorities=np.array([0.0]),
            options=options,
        )

        assert weights == pytest.approx([0.5, 0.5])

    def test_censoring_removes_later_exiting_control(
        self, followup_scenario: FollowupScenario
    ) -> None:
        pseudo, audit, censoring = build_followup_cells(
            followup_scenario.chosen,
            followup_scenario.pairs,
            followup_scenario.carrier_market,
            followup_scenario.market_panel,
            followup_scenario.options,
        )
        fare = pseudo["log_average_fare"]
        event_control = fare.loc[
            fare["event_time"].eq(0) & fare["is_treated_market"].eq(0),
            "log_average_fare",
        ]
        counts = summarize_event_time_cells(audit)

        assert (
            censoring.set_index("control_market").loc[
                "CONTROL-A", "first_censored_event_time"
            ]
            == 0
        )
        assert event_control.iloc[0] == pytest.approx(np.log(150))
        assert (
            counts.loc[
                counts["outcome"].eq("log_average_fare") & counts["event_time"].eq(0),
                "complete_cells",
            ].iloc[0]
            == 1
        )
        assert (
            counts.loc[
                counts["outcome"].eq("log_average_fare") & counts["event_time"].eq(0),
                "usable_control_assignments",
            ].iloc[0]
            == 1
        )

    def test_complete_set_rule_drops_cell_after_any_control_exit(
        self, followup_scenario: FollowupScenario
    ) -> None:
        options = replace(
            followup_scenario.options, censor_mode=CensorMode.COMPLETE_SET
        )
        _, audit, _ = build_followup_cells(
            followup_scenario.chosen,
            followup_scenario.pairs,
            followup_scenario.carrier_market,
            followup_scenario.market_panel,
            options,
        )
        fare = audit.loc[audit["outcome"].eq("log_average_fare")]

        assert fare.loc[fare["event_time"].eq(-1), "complete"].iloc[0]
        assert not fare.loc[fare["event_time"].eq(0), "complete"].iloc[0]

    @pytest.mark.parametrize(
        ("consecutive", "expected"),
        [
            pytest.param(1, 0, id="first-inactive"),
            pytest.param(2, 2, id="two-consecutive-inactive"),
        ],
    )
    def test_censoring_threshold(self, consecutive: int, expected: int) -> None:
        active = {
            ("CONTROL", "F9", "2023Q2"),
        }

        assert (
            first_inactive_quarter(
                active,
                "CONTROL",
                "F9",
                cast(pd.Period, pd.Period("2023Q1")),
                consecutive,
            )
            == expected
        )
