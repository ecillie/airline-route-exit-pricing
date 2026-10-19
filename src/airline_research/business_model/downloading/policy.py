"""Validation for business-model collection requests."""

from dataclasses import dataclass

from .domain import DownloadOptions


@dataclass(slots=True, kw_only=True, frozen=True)
class DownloadRequestPolicy:
    def find_violation(self, options: DownloadOptions) -> ValueError | None:
        if options.end_year < options.start_year:
            return ValueError("end year must not precede start year")
        return None
