"""Validation for airport-location command options."""

from dataclasses import dataclass

from .domain import AirportLocationOptions


@dataclass(slots=True, kw_only=True, frozen=True)
class AirportChunkPolicy:
    options: AirportLocationOptions

    def find_violation(self) -> ValueError | None:
        if self.options.chunksize >= 1:
            return None
        return ValueError("--chunksize must be positive.")
