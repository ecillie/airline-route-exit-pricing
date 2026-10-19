"""Monthly exit episodes with return and finite competitor continuation."""

import pandas as pd
import pytest

from airline_research.route_exits.analysis import identify_exit_episodes


@pytest.fixture
def returning_route_months() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    service = (
        ("AA", pd.period_range("2021-01", "2021-12", freq="M")),
        ("AA", pd.period_range("2023-01", "2023-01", freq="M")),
        ("DL", pd.period_range("2022-01", "2022-06", freq="M")),
    )
    for carrier, months in service:
        for month in months:
            rows.append(
                {
                    "route": "AAA-BBB",
                    "airport_1": "AAA",
                    "airport_2": "BBB",
                    "city_1": "Alpha",
                    "city_2": "Beta",
                    "carrier": carrier,
                    "carrier_name": carrier,
                    "month": month,
                    "active": True,
                    "departures": 1.0,
                    "seats": 100.0,
                    "passengers": 80.0,
                }
            )
    return pd.DataFrame(rows)


def test_returning_episode_has_finite_competitor_continuation(
    returning_route_months: pd.DataFrame,
) -> None:
    events = identify_exit_episodes(
        returning_route_months,
        min_absence_months=12,
        min_active_months_before_exit=12,
        min_performed_flights_before_exit=10,
        require_competing_airline_at_exit=True,
    )

    assert len(events) == 1
    event = events.iloc[0]
    assert event["carrier"] == "AA"
    assert event["exit_start_month"] == "2022-01"
    assert event["return_month"] == "2023-01"
    assert event["observed_absence_months"] == 12
    assert event["exit_status"] == "returned_after_at_least_one_year"
    assert event["continuous_other_airline_service_months"] == 6
    assert event["continuous_other_airline_service_through"] == "2022-06"
    assert event["other_airline_continuation_status"] == "other_airline_service_ended"
