"""ULCC exit eligibility keeps inclusive thresholds and rejection priorities."""

import pytest

from airline_research.ulcc.config import ExitRules
from airline_research.ulcc.policy import ExitEligibilityPolicy, ExitExclusion


class TestExitEligibilityPolicy:
    @pytest.fixture
    def policy(self) -> ExitEligibilityPolicy:
        return ExitEligibilityPolicy(
            rules=ExitRules(
                min_pre_quarters=4,
                min_post_quarters=5,
                min_pre_departures=12,
                min_pre_active_quarters=3,
                max_gap_quarters=1,
                require_other_service_quarters=5,
            )
        )

    def test_window_requires_five_post_quarters(
        self, policy: ExitEligibilityPolicy
    ) -> None:
        assert policy.find_window_violation(9, 4) is None
        assert policy.find_window_violation(8, 4) is ExitExclusion.POST_WINDOW_TOO_SHORT
        assert policy.find_window_violation(4, 4) is ExitExclusion.NO_EXIT_QUARTER

    def test_pre_window_and_gap_boundaries(self, policy: ExitEligibilityPolicy) -> None:
        assert policy.find_pre_window_violation(4) is None
        assert policy.find_pre_window_violation(3) is ExitExclusion.PRE_WINDOW_TOO_SHORT
        assert policy.find_pre_activity_violation(4, 3) is None
        assert (
            policy.find_pre_activity_violation(4, 2)
            is ExitExclusion.PRE_ACTIVITY_TOO_LOW
        )
        assert (
            policy.find_pre_activity_violation(5, 3) is ExitExclusion.PRE_GAP_TOO_LARGE
        )

    def test_departures_post_and_competitor_boundaries(
        self, policy: ExitEligibilityPolicy
    ) -> None:
        assert policy.find_departures_violation(12) is None
        assert (
            policy.find_departures_violation(11) is ExitExclusion.PRE_DEPARTURES_TOO_LOW
        )
        assert policy.find_post_service_violation(False) is None
        assert (
            policy.find_post_service_violation(True)
            is ExitExclusion.POST_SERVICE_PRESENT
        )
        assert policy.find_other_service_violation(5) is None
        assert (
            policy.find_other_service_violation(4)
            is ExitExclusion.OTHER_SERVICE_TOO_LOW
        )
