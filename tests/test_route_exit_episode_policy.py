"""Monthly episode windows and eligibility thresholds."""

import pandas as pd
import pytest

from airline_research.route_exits.domain import EpisodeWindow
from airline_research.route_exits.policy import (
    EpisodeEligibilityPolicy,
    EpisodeExclusion,
)


def month(value: str) -> pd.Period:
    period = pd.Period(value, freq="M")
    assert isinstance(period, pd.Period)
    return period


@pytest.fixture
def episode_windows() -> tuple[EpisodeWindow, EpisodeWindow]:
    returning = EpisodeWindow(
        last_service=month("2021-12"),
        return_month=month("2023-01"),
        observation_end=month("2023-01"),
    )
    censored = EpisodeWindow(
        last_service=month("2021-12"),
        return_month=None,
        observation_end=month("2022-12"),
    )
    return returning, censored


@pytest.fixture
def eligibility_policy() -> EpisodeEligibilityPolicy:
    return EpisodeEligibilityPolicy(
        min_absence_months=12,
        min_active_months_before_exit=12,
        min_performed_flights_before_exit=10,
        require_competing_airline_at_exit=True,
    )


def test_episode_window_counts_returning_and_censored_absence(
    episode_windows: tuple[EpisodeWindow, EpisodeWindow],
) -> None:
    returning, censored = episode_windows

    assert returning.exit_month == censored.exit_month == month("2022-01")
    assert returning.absence_end == censored.absence_end == month("2022-12")
    assert returning.absence_months == censored.absence_months == 12
    assert returning.lookback_start == censored.lookback_start == month("2021-01")


def test_episode_policy_includes_thresholds_and_names_each_rejection(
    eligibility_policy: EpisodeEligibilityPolicy,
) -> None:
    assert eligibility_policy.find_absence_violation(12) is None
    assert eligibility_policy.find_pre_activity_violation(12) is None
    assert eligibility_policy.find_departures_violation(10) is None
    assert eligibility_policy.find_competitor_violation(True) is None
    assert (
        eligibility_policy.find_absence_violation(11)
        is EpisodeExclusion.ABSENCE_TOO_SHORT
    )
    assert (
        eligibility_policy.find_pre_activity_violation(11)
        is EpisodeExclusion.PRE_ACTIVE_MONTHS_TOO_FEW
    )
    assert (
        eligibility_policy.find_departures_violation(9)
        is EpisodeExclusion.PRE_FLIGHTS_TOO_FEW
    )
    assert (
        eligibility_policy.find_competitor_violation(False)
        is EpisodeExclusion.COMPETITOR_MISSING
    )
