"""Argument invariants for monthly route-exit analysis."""

from dataclasses import dataclass

import pandas as pd

from .domain import MonthlyExitOptions


@dataclass(slots=True, frozen=True)
class MonthlyExitPolicy:
    options: MonthlyExitOptions

    def find_violation(self) -> ValueError | None:
        if self.options.min_absence_months < 1:
            return ValueError("--min-absence-months must be at least 1.")
        if not 1 <= self.options.min_active_months_before_exit <= 12:
            return ValueError("--min-active-months-before-exit must be between 1 and 12.")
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
