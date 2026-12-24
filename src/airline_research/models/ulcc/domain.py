"""Values and eligibility rules for quarterly ULCC exits."""

from dataclasses import dataclass
from enum import StrEnum, auto

ULCC_DEFAULT = ("F9", "NK", "G4")


@dataclass(slots=True, frozen=True)
class ExitRules:
    min_pre_quarters: "int"
    min_post_quarters: "int"
    min_pre_departures: "float"
    min_pre_active_quarters: "int"
    max_gap_quarters: "int"
    require_other_service_quarters: "int"


class ExitExclusion(StrEnum):
    NO_EXIT_QUARTER = auto()
    POST_WINDOW_TOO_SHORT = auto()
    PRE_WINDOW_TOO_SHORT = auto()
    PRE_ACTIVITY_TOO_LOW = auto()
    PRE_GAP_TOO_LARGE = auto()
    PRE_DEPARTURES_TOO_LOW = auto()
    POST_SERVICE_PRESENT = auto()
    OTHER_SERVICE_TOO_LOW = auto()


@dataclass(slots=True, frozen=True)
class ExitEligibilityPolicy:
    rules: ExitRules

    def find_window_violation(
        self, observed_quarters: int, exit_index: int
    ) -> ExitExclusion | None:
        if exit_index >= observed_quarters:
            return ExitExclusion.NO_EXIT_QUARTER
        if observed_quarters - exit_index < self.rules.min_post_quarters:
            return ExitExclusion.POST_WINDOW_TOO_SHORT
        return None

    def find_pre_window_violation(self, observed_quarters: int) -> ExitExclusion | None:
        if observed_quarters < self.rules.min_pre_quarters:
            return ExitExclusion.PRE_WINDOW_TOO_SHORT
        return None

    def find_pre_activity_violation(
        self, observed_quarters: int, active_quarters: int
    ) -> ExitExclusion | None:
        if active_quarters < self.rules.min_pre_active_quarters:
            return ExitExclusion.PRE_ACTIVITY_TOO_LOW
        if observed_quarters - active_quarters > self.rules.max_gap_quarters:
            return ExitExclusion.PRE_GAP_TOO_LARGE
        return None

    def find_departures_violation(self, departures: float) -> ExitExclusion | None:
        if departures < self.rules.min_pre_departures:
            return ExitExclusion.PRE_DEPARTURES_TOO_LOW
        return None

    def find_post_service_violation(self, active: bool) -> ExitExclusion | None:
        if active:
            return ExitExclusion.POST_SERVICE_PRESENT
        return None

    def find_other_service_violation(self, active_quarters: int) -> ExitExclusion | None:
        if active_quarters < self.rules.require_other_service_quarters:
            return ExitExclusion.OTHER_SERVICE_TOO_LOW
        return None
