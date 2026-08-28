import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.dataset_builder.assign_carrier_category import add_carrier_type
from src.dataset_builder.flights_pipeline import (
    attribute_t100_to_marketing,
    build_carrier_crosswalk,
    clean_db1b,
    merge_datasets,
)
from src.dataset_builder.identify_exits import label_affected_routes


class DatasetBuilderTests(unittest.TestCase):
    def test_clean_db1b_keeps_nonstop_and_weights_fares(self) -> None:
        raw = pd.DataFrame(
            [
                {
                    "Year": 2024,
                    "Quarter": 1,
                    "Origin": "AAA",
                    "Dest": "BBB",
                    "TkCarrier": "AA",
                    "Passengers": 2,
                    "MktFare": 100.0,
                    "MktDistance": 500.0,
                    "MktCoupons": 1,
                },
                {
                    "Year": 2024,
                    "Quarter": 1,
                    "Origin": "BBB",
                    "Dest": "AAA",
                    "TkCarrier": "AA",
                    "Passengers": 1,
                    "MktFare": 200.0,
                    "MktDistance": 500.0,
                    "MktCoupons": 1,
                },
                {
                    "Year": 2024,
                    "Quarter": 1,
                    "Origin": "AAA",
                    "Dest": "BBB",
                    "TkCarrier": "AA",
                    "Passengers": 100,
                    "MktFare": 1.0,
                    "MktDistance": 900.0,
                    "MktCoupons": 2,
                },
            ]
        )

        result = clean_db1b(raw)

        self.assertEqual(len(result), 1)
        self.assertEqual(result.loc[0, "db1b_passengers"], 3)
        self.assertAlmostEqual(result.loc[0, "avg_fare"], 400 / 3)
        self.assertEqual(result.loc[0, "route"], "AAA-BBB")

    def test_t100_crosswalk_allocates_and_conserves_totals(self) -> None:
        detail = pd.DataFrame(
            [
                {
                    "route": "AAA-BBB",
                    "airport_1": "AAA",
                    "airport_2": "BBB",
                    "year": 2024,
                    "quarter": 1,
                    "carrier": "AA",
                    "operating_carrier": "OH",
                    "scheduled_flights": 80,
                    "performed_flights": 75,
                    "cancellations": 5,
                },
                {
                    "route": "AAA-BBB",
                    "airport_1": "AAA",
                    "airport_2": "BBB",
                    "year": 2024,
                    "quarter": 1,
                    "carrier": "UA",
                    "operating_carrier": "OH",
                    "scheduled_flights": 30,
                    "performed_flights": 25,
                    "cancellations": 5,
                },
            ]
        )
        t100 = pd.DataFrame(
            [
                {
                    "route": "AAA-BBB",
                    "airport_1": "AAA",
                    "airport_2": "BBB",
                    "year": 2024,
                    "quarter": 1,
                    "carrier": "OH",
                    "departures": 100.0,
                    "scheduled_departures": 110.0,
                    "seats": 5000.0,
                    "t100_passengers": 4000.0,
                    "t100_distance": 500.0,
                    "payload": 1000.0,
                }
            ]
        )

        result = attribute_t100_to_marketing(
            t100,
            build_carrier_crosswalk(detail),
        ).set_index("carrier")

        self.assertAlmostEqual(result.loc["AA", "departures"], 75.0)
        self.assertAlmostEqual(result.loc["UA", "departures"], 25.0)
        self.assertAlmostEqual(result["departures"].sum(), 100.0)
        self.assertTrue(
            result["t100_attribution_method"].eq("operator_crosswalk").all()
        )

    def test_merge_is_unique_and_distinguishes_db1b_coverage(self) -> None:
        keys = {
            "route": "AAA-BBB",
            "airport_1": "AAA",
            "airport_2": "BBB",
            "year": 2025,
            "quarter": 3,
            "carrier": "AA",
        }
        ontime = pd.DataFrame(
            [{**keys, "scheduled_flights": 10, "performed_flights": 9}]
        )
        t100 = pd.DataFrame([{**keys, "departures": 9.0}])
        db1b = pd.DataFrame(
            columns=[*keys, "db1b_passengers", "avg_fare"]
        )

        result = merge_datasets(ontime, t100, db1b)

        self.assertEqual(len(result), 1)
        self.assertEqual(result.loc[0, "t100_matched"], 1)
        self.assertEqual(result.loc[0, "db1b_matched"], 0)
        self.assertEqual(result.loc[0, "db1b_in_coverage"], 0)

    def test_exit_and_return_quarters_bound_affected_indicator(self) -> None:
        flights = pd.DataFrame(
            {
                "route": ["AAA-BBB"] * 4,
                "carrier": ["AA"] * 4,
                "year": [2024] * 4,
                "quarter": [1, 2, 3, 4],
            }
        )
        exits = pd.DataFrame(
            [
                {
                    "route": "AAA-BBB",
                    "carrier": "AA",
                    "exit_start_month": "2024-04",
                    "return_month": "2024-10",
                    "exit_status": "returned",
                }
            ]
        )

        result = label_affected_routes(flights, exits)

        self.assertEqual(result["affected"].tolist(), [0, 1, 1, 0])

    def test_carrier_category_mapping_includes_unclassified(self) -> None:
        scores = pd.DataFrame(
            [
                {
                    "carrier": "F9",
                    "spectrum_score": 0.3,
                    "spectrum_side": "closer_to_lcc",
                },
                {
                    "carrier": "OO",
                    "spectrum_score": 0.4,
                    "spectrum_side": "partial_closer_to_lcc",
                },
                {
                    "carrier": "AA",
                    "spectrum_score": 0.7,
                    "spectrum_side": "closer_to_fsnc",
                },
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scores.csv"
            scores.to_csv(path, index=False)
            result = add_carrier_type(
                pd.DataFrame({"carrier": ["F9", "OO", "AA", "ZZ"]}),
                path,
            ).set_index("carrier")

        self.assertEqual(result.loc["F9", "carrier_type"], "lcc")
        self.assertEqual(result.loc["OO", "carrier_type"], "hybrid")
        self.assertEqual(result.loc["AA", "carrier_type"], "legacy")
        self.assertEqual(result.loc["ZZ", "carrier_type"], "unclassified")
        self.assertEqual(result.loc["ZZ", "is_carrier_type_classified"], 0)


if __name__ == "__main__":
    unittest.main()
