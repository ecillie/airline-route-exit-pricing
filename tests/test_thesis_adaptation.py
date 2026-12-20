from dataclasses import dataclass

import numpy as np
import pandas as pd
import pytest

from airline_research.ulcc.thesis_adaptation.services import (
    build_airport_demand_cells,
    build_fare_analysis_cells,
)


@dataclass(slots=True, kw_only=True, frozen=True)
class ThesisScenario:
    fare: pd.DataFrame
    passengers: pd.DataFrame
    chosen: pd.DataFrame
    censoring: pd.DataFrame
    pairs: pd.DataFrame
    markets: pd.DataFrame


class TestThesisAdaptation:
    @pytest.fixture
    def scenario(self) -> ThesisScenario:
        chosen = pd.DataFrame(
            [
                {"stack_id": "event", "market": "A-C", "match_weight": 0.5},
                {"stack_id": "event", "market": "D-E", "match_weight": 0.5},
            ]
        )
        censoring = pd.DataFrame(
            [
                {
                    "stack_id": "event",
                    "control_market": "A-C",
                    "first_censored_event_time": 0,
                },
                {
                    "stack_id": "event",
                    "control_market": "D-E",
                    "first_censored_event_time": 5,
                },
            ]
        )
        pairs = pd.DataFrame([{"stack_id": "event", "treated_market": "A-B"}])
        markets = pd.DataFrame(
            [
                {
                    "market": market,
                    "airport_1": market[0],
                    "airport_2": market[2],
                    "quarter": quarter,
                    "t100_passengers": passengers,
                    "seats": seats,
                }
                for quarter in ("2022Q4", "2023Q1")
                for market, passengers, seats in (
                    ("A-B", 100.0, 200.0),
                    ("A-C", 50.0, 100.0),
                    ("D-E", 80.0, 160.0),
                )
            ]
        )
        fare = pd.DataFrame(
            [
                {
                    "stack_id": "event",
                    "quarter": quarter,
                    "event_time": event_time,
                    "is_treated_market": treated,
                    "log_average_fare": value,
                }
                for quarter, event_time in (("2022Q4", -1), ("2023Q1", 0))
                for treated, value in ((1, np.log(200)), (0, np.log(150)))
            ]
        )
        passengers = fare.rename(columns={"log_average_fare": "log1p_t100_passengers"})
        return ThesisScenario(
            fare=fare,
            passengers=passengers,
            chosen=chosen,
            censoring=censoring,
            pairs=pairs,
            markets=markets,
        )

    def test_fare_cells_use_fixed_controls_and_censor_after_exit(
        self, scenario: ThesisScenario
    ) -> None:
        cells = build_fare_analysis_cells(
            scenario.fare,
            scenario.chosen,
            scenario.censoring,
            scenario.pairs,
            scenario.markets,
        ).set_index("event_time")

        assert cells.loc[-1, "control_markets"] == "A-C|D-E"
        assert cells.loc[0, "control_markets"] == "D-E"
        assert cells.loc[0, "passenger_difference"] == pytest.approx(
            np.log1p(100) - np.log1p(80)
        )

    def test_airport_demand_excludes_anchor_route_from_adjacent_total(
        self, scenario: ThesisScenario
    ) -> None:
        cells = build_airport_demand_cells(
            scenario.passengers,
            scenario.chosen,
            scenario.censoring,
            scenario.pairs,
            scenario.markets,
        ).set_index("event_time")

        assert cells.loc[-1, "treated_airport_passengers"] == 250
        assert cells.loc[-1, "treated_adjacent_passengers"] == 50
        assert cells.loc[0, "control_adjacent_passengers"] == 0
