"""Values and eligibility rules for route-exit detection."""

from dataclasses import dataclass
from enum import StrEnum, auto
from typing import cast

import pandas as pd


class CarrierLevel(StrEnum):
    MARKETING = auto()
    OPERATOR = auto()


@dataclass(slots=True, frozen=True)
class EpisodeWindow:
    last_service: pd.Period
    return_month: pd.Period | None
    observation_end: pd.Period

    @property
    def exit_month(self) -> pd.Period:
        return self.last_service + 1

    @property
    def absence_end(self) -> pd.Period:
        return (
            cast(pd.Period, self.return_month - 1)
            if self.return_month is not None
            else self.observation_end
        )

    @property
    def absence_months(self) -> int:
        return int(self.absence_end.ordinal - self.exit_month.ordinal + 1)

    @property
    def lookback_start(self) -> pd.Period:
        return cast(pd.Period, self.last_service - 11)


@dataclass(slots=True, frozen=True)
class ContinuingService:
    months: int
    through: pd.Period | None
    status: str
    summary: str


class EpisodeExclusion(StrEnum):
    ABSENCE_TOO_SHORT = auto()
    PRE_ACTIVE_MONTHS_TOO_FEW = auto()
    PRE_FLIGHTS_TOO_FEW = auto()
    COMPETITOR_MISSING = auto()


@dataclass(slots=True, frozen=True)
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

    def find_competitor_violation(self, has_competitor: bool) -> EpisodeExclusion | None:
        if self.require_competing_airline_at_exit and has_competitor is False:
            return EpisodeExclusion.COMPETITOR_MISSING
        return None
