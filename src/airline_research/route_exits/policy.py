"""Argument invariants for monthly route-exit analysis."""

from dataclasses import dataclass
from enum import StrEnum, auto

import pandas as pd

from .domain import MonthlyExitOptions


class EpisodeExclusion(StrEnum):
    ABSENCE_TOO_SHORT = auto()
    PRE_ACTIVE_MONTHS_TOO_FEW = auto()
    PRE_FLIGHTS_TOO_FEW = auto()
    COMPETITOR_MISSING = auto()


@dataclass(slots=True, kw_only=True, frozen=True)
class EpisodeEligibilityPolicy:
    min_absence_months: int
    min_active_months_before_exit: int
    min_performed_flights_before_exit: float
    require_competing_airline_at_exit: bool

    def find_absence_violation(self, months: int) -> EpisodeExclusion | None:
        if months < self.min_absence_months:
            return EpisodeExclusion.ABSENCE_TOO_SHORT
        return None

    def find_pre_activity_violation(self, months: int) -> EpisodeExclusion | None:
        if months < self.min_active_months_before_exit:
            return EpisodeExclusion.PRE_ACTIVE_MONTHS_TOO_FEW
        return None

    def find_departures_violation(self, departures: float) -> EpisodeExclusion | None:
        if departures < self.min_performed_flights_before_exit:
            return EpisodeExclusion.PRE_FLIGHTS_TOO_FEW
        return None

    def find_competitor_violation(
        self, has_competitor: bool
    ) -> EpisodeExclusion | None:
        if self.require_competing_airline_at_exit and has_competitor is False:
            return EpisodeExclusion.COMPETITOR_MISSING
        return None


@dataclass(slots=True, kw_only=True, frozen=True)
class MonthlyExitPolicy:
    options: MonthlyExitOptions

    def find_violation(self) -> ValueError | None:
        if self.options.min_absence_months < 1:
            return ValueError("--min-absence-months must be at least 1.")
        if not 1 <= self.options.min_active_months_before_exit <= 12:
            return ValueError(
                "--min-active-months-before-exit must be between 1 and 12."
            )
        if self.options.min_performed_flights_before_exit < 0:
            return ValueError("--min-performed-flights-before-exit cannot be negative.")
        if self.options.min_active_departures <= 0:
            return ValueError("--min-active-departures must be positive.")
        if self.options.start_month in (None, "") or self.options.end_month in (
            None,
            "",
        ):
            return None
        start = pd.Period(self.options.start_month, freq="M")
        end = pd.Period(self.options.end_month, freq="M")
        if (
            isinstance(start, pd.Period)
            and isinstance(end, pd.Period)
            and end.ordinal < start.ordinal
        ):
            return ValueError("--end-month must not precede --start-month.")
        return None
