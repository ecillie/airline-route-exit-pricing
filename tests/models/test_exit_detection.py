"""Pin the events exit detection finds on a small hand-built monthly table."""

import pandas as pd

from airline_research.models.route_exits import EVENT_COLUMNS, identify_exit_episodes


def _monthly() -> pd.DataFrame:
    """AA flies 2018, leaves, and returns in March 2020; DL flies throughout."""
    spells = {
        "AA": ("American Airlines", [("2018-01", "2018-12"), ("2020-03", "2020-04")], 10.0),
        # DL's blank name makes the known-carrier fallback supply it.
        "DL": ("", [("2018-01", "2020-12")], 20.0),
    }
    rows = [
        {
            "route": "AUS-BOS",
            "airport_1": "AUS",
            "airport_2": "BOS",
            "city_1": "Austin",
            "city_2": "Boston",
            "carrier": carrier,
            "carrier_name": name,
            "month": month,
            "active": True,
            "departures": departures,
            "seats": departures * 100,
            "passengers": departures * 80,
        }
        for carrier, (name, ranges, departures) in spells.items()
        for first, last in ranges
        for month in pd.period_range(first, last, freq="M")
    ]
    return pd.DataFrame(rows)


def test_lasting_exit_with_later_return_and_competitor():
    events = identify_exit_episodes(
        _monthly(), min_absence_months=12, min_active_months_before_exit=12
    )

    expected = {
        "route": "AUS-BOS",
        "airport_1": "AUS",
        "airport_2": "BOS",
        "city_1": "Austin",
        "city_2": "Boston",
        "carrier": "AA",
        "airline": "American Airlines",
        "operating_carriers_prior_12": "AA - American Airlines",
        "competing_airline_count_at_exit": 1,
        "competing_airlines_at_exit": "DL - Delta Air Lines (20 performed flights)",
        "competing_departures_at_exit": 20.0,
        "continued_by_other_airline_after_exit": True,
        "continuous_other_airline_service_months": 24,
        "continuous_other_airline_service_through": "2020-12",
        "other_airline_continuation_status": "still_served_by_other_airline_at_sample_end",
        "airlines_during_continuous_service": (
            "DL - Delta Air Lines (24 active months; 480 performed flights; 2019-01 to 2020-12)"
        ),
        "first_observed_service_month": "2018-01",
        "last_service_month": "2018-12",
        "exit_start_month": "2019-01",
        "one_year_absence_verified_through": "2019-12",
        "return_month": "2020-03",
        "absence_observed_through": "2020-02",
        "observed_absence_months": 14,
        "exit_status": "returned_after_at_least_one_year",
        "active_months_in_prior_12": 12,
        "departures_in_prior_12": 120.0,
        "seats_in_prior_12": 12000.0,
        "passengers_in_prior_12": 9600.0,
        "sample_start_month": "2018-01",
        "sample_end_month": "2020-12",
    }
    pd.testing.assert_frame_equal(events, pd.DataFrame([expected], columns=list(EVENT_COLUMNS)))
