import warnings
from pathlib import Path

import pandas as pd
import pytest

from airline_research.dataset_builder.assign_carrier_category import add_carrier_type
from airline_research.dataset_builder.flights_pipeline import (
    attribute_t100_to_marketing,
    build_carrier_crosswalk,
    clean_db1b,
    merge_datasets,
)
from airline_research.dataset_builder.identify_exits import label_affected_routes


class TestDatasetBuilder:
    @pytest.fixture
    def db1b_nonstop_rows(self) -> pd.DataFrame:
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

        return raw

    def test_clean_db1b_keeps_nonstop_and_weights_fares(
        self, db1b_nonstop_rows: pd.DataFrame
    ) -> None:
        result = clean_db1b(db1b_nonstop_rows)

        assert len(result) == 1
        assert result.loc[0, "db1b_passengers"] == 3
        assert result.loc[0, "avg_fare"] == pytest.approx(400 / 3)
        assert result.loc[0, "route"] == "AAA-BBB"

    @pytest.fixture
    def crosswalk_rows(self) -> tuple[pd.DataFrame, pd.DataFrame]:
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

        return detail, t100

    def test_t100_crosswalk_allocates_and_conserves_totals(
        self, crosswalk_rows: tuple[pd.DataFrame, pd.DataFrame]
    ) -> None:
        detail, t100 = crosswalk_rows
        result = attribute_t100_to_marketing(
            t100,
            build_carrier_crosswalk(detail),
        ).set_index("carrier")

        assert result.loc["AA", "departures"] == pytest.approx(75.0)
        assert result.loc["UA", "departures"] == pytest.approx(25.0)
        assert result["departures"].sum() == pytest.approx(100.0)
        assert result["t100_attribution_method"].eq("operator_crosswalk").all()

    @pytest.fixture
    def cancelled_only_crosswalk_rows(
        self, crosswalk_rows: tuple[pd.DataFrame, pd.DataFrame]
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        detail, t100 = crosswalk_rows
        detail = detail.copy()
        detail["performed_flights"] = 0
        detail["scheduled_flights"] = [200, 100]
        detail["cancellations"] = [200, 100]
        return detail, t100

    def test_cancelled_only_crosswalk_uses_scheduled_shares_without_warning(
        self, cancelled_only_crosswalk_rows: tuple[pd.DataFrame, pd.DataFrame]
    ) -> None:
        detail, t100 = cancelled_only_crosswalk_rows

        with warnings.catch_warnings():
            warnings.simplefilter("error", FutureWarning)
            crosswalk = build_carrier_crosswalk(detail)
            attributed = attribute_t100_to_marketing(t100, crosswalk)

        shares = crosswalk.set_index("marketing_carrier")["attribution_share"]
        assert shares["AA"] == pytest.approx(2 / 3)
        assert shares["UA"] == pytest.approx(1 / 3)
        assert attributed["departures"].sum() == pytest.approx(100.0)

    @pytest.fixture
    def uncovered_db1b_rows(self) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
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
        db1b = pd.DataFrame(columns=pd.Index([*keys, "db1b_passengers", "avg_fare"]))

        return ontime, t100, db1b

    def test_merge_is_unique_and_distinguishes_db1b_coverage(
        self, uncovered_db1b_rows: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]
    ) -> None:
        result = merge_datasets(*uncovered_db1b_rows)

        assert len(result) == 1
        assert result.loc[0, "t100_matched"] == 1
        assert result.loc[0, "db1b_matched"] == 0
        assert result.loc[0, "db1b_in_coverage"] == 0

    @pytest.fixture
    def returned_route_rows(self) -> tuple[pd.DataFrame, pd.DataFrame]:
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

        return flights, exits

    def test_exit_and_return_quarters_bound_affected_indicator(
        self, returned_route_rows: tuple[pd.DataFrame, pd.DataFrame]
    ) -> None:
        result = label_affected_routes(*returned_route_rows)

        assert result["affected"].tolist() == [0, 1, 1, 0]

    @pytest.fixture
    def carrier_scores_path(self, tmp_path: Path) -> Path:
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
        path = tmp_path / "scores.csv"
        scores.to_csv(path, index=False)
        return path

    def test_carrier_category_mapping_includes_unclassified(
        self, carrier_scores_path: Path
    ) -> None:
        result = add_carrier_type(
            pd.DataFrame({"carrier": ["F9", "OO", "AA", "ZZ"]}),
            carrier_scores_path,
        ).set_index("carrier")

        assert result.loc["F9", "carrier_type"] == "lcc"
        assert result.loc["OO", "carrier_type"] == "hybrid"
        assert result.loc["AA", "carrier_type"] == "legacy"
        assert result.loc["ZZ", "carrier_type"] == "unclassified"
        assert result.loc["ZZ", "is_carrier_type_classified"] == 0
