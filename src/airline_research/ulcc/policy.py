"""CLI invariants for quarterly ULCC exits."""

from dataclasses import dataclass

from .domain import QuarterlyExitOptions


@dataclass(slots=True, frozen=True)
class QuarterlyExitPolicy:
    options: QuarterlyExitOptions

    def find_violation(self) -> ValueError | None:
        if self.options.min_pre_quarters < 1 or self.options.min_post_quarters < 1:
            return ValueError("Pre- and post-exit windows must each be at least 1 quarter.")
        if self.options.min_pre_active_quarters > self.options.min_pre_quarters:
            return ValueError("--min-pre-active-quarters cannot exceed --min-pre-quarters.")
        if self.options.min_pre_active_quarters < 0 or self.options.max_gap_quarters < 0:
            return ValueError("Active-quarter and gap thresholds cannot be negative.")
        if self.options.require_other_service_quarters < 0:
            return ValueError("--require-other-service-quarters cannot be negative.")
        if self.options.fare_min > self.options.fare_max:
            return ValueError("--fare-min cannot exceed --fare-max.")
        return None
