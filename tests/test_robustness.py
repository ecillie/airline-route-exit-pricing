import unittest

import numpy as np
import pandas as pd

from src.ulcc.robustness import (
    SPECIFICATION_STABILITY_ORDER,
    EventStudySettings,
    estimate_event_study,
    estimate_specification_stability,
)
from src.ulcc.robustness_cli import build_parser, resolve_checks


class SpecificationStabilityTests(unittest.TestCase):
    def synthetic_panel(self) -> pd.DataFrame:
        rows = []
        rng = np.random.default_rng(20260905)
        quarters = pd.period_range("2021Q1", periods=9, freq="Q")
        for stack_number in range(12):
            stack_id = f"event_{stack_number}"
            carrier = ("F9", "NK", "G4")[stack_number % 3]
            stack_shift = stack_number * 0.015
            for treated in (0, 1):
                market = f"market_{stack_number}_{treated}"
                market_shift = treated * 0.04
                departure_level = 100 + stack_number + rng.normal(0, 4)
                route_distance = 500 + 10 * stack_number + rng.normal(0, 35)
                active_carriers = 3.0 + rng.normal(0, 0.25)
                passenger_hhi = 0.4 + rng.normal(0, 0.025)
                unit_trend = rng.normal(0, 0.002)
                for event_time, quarter in zip(range(-4, 5), quarters):
                    known_effect = 0.18 * treated * (event_time >= 0)
                    noise = rng.normal(0, 0.006)
                    rows.append(
                        {
                            "stack_id": stack_id,
                            "market": market,
                            "quarter": quarter,
                            "is_treated_market": treated,
                            "event_time": event_time,
                            "comparison_weight": 1.0,
                            "stack_exiting_carrier": carrier,
                            "log_average_fare": (
                                5.0
                                + stack_shift
                                + market_shift
                                + 0.01 * event_time
                                + unit_trend * event_time
                                + known_effect
                                + noise
                            ),
                            "departures": departure_level + 2 * event_time,
                            "route_distance": route_distance,
                            "active_carriers": active_carriers,
                            "passenger_hhi": passenger_hhi,
                        }
                    )
        return pd.DataFrame(rows)

    def test_cli_accepts_specification_stability(self) -> None:
        args = build_parser().parse_args(
            ["--checks", "specification-stability"]
        )
        self.assertEqual(args.checks, ["specification-stability"])

    def test_all_includes_specification_stability(self) -> None:
        self.assertIn("specification-stability", resolve_checks(["all"]))

    def test_expected_order_coefficients_and_metadata(self) -> None:
        results = estimate_specification_stability(
            self.synthetic_panel(),
            "log_average_fare",
            EventStudySettings(),
        )
        self.assertEqual(
            results["specification"].tolist(),
            list(SPECIFICATION_STABILITY_ORDER),
        )
        self.assertTrue(results["coefficient"].notna().all())
        self.assertTrue(results["standard_error"].notna().all())
        self.assertTrue(results["coefficient"].gt(0).all())
        self.assertEqual(
            results.loc[2, "controls"],
            "pre_mean_outcome|pre_outcome_trend|pre_log_departures|"
            "pre_active_carriers|pre_passenger_hhi|route_distance_baseline",
        )
        self.assertEqual(
            results.loc[5, "fixed_effects"],
            "stack-by-market; stack-by-quarter",
        )
        self.assertTrue(results.loc[5, "preferred_specification"])

    def test_missing_outcome_has_useful_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "Outcome 'missing_outcome' is unavailable"):
            estimate_specification_stability(
                self.synthetic_panel(),
                "missing_outcome",
                EventStudySettings(),
            )

    def test_parallel_trends_uses_every_nonreference_pre_period(self) -> None:
        _, parallel, _ = estimate_event_study(
            self.synthetic_panel(),
            "log_average_fare",
            EventStudySettings(reference_period=-2),
        )

        self.assertEqual(parallel.loc[0, "lead_periods"], "-4|-3|-1")
        self.assertEqual(parallel.loc[0, "df_numerator"], 3.0)

    def test_event_study_requires_pretreatment_reference(self) -> None:
        with self.assertRaisesRegex(ValueError, "must be pretreatment"):
            estimate_event_study(
                self.synthetic_panel(),
                "log_average_fare",
                EventStudySettings(reference_period=0),
            )


if __name__ == "__main__":
    unittest.main()
