"""Values for the quarterly ULCC input download."""

from dataclasses import dataclass


@dataclass(slots=True, frozen=True)
class QuarterlyExitOptions:
    t100: tuple[str, ...] = ("data/raw/t100",)
    db1b: tuple[str, ...] = ("data/raw/db1b",)
    start_quarter: str | None = None
    end_quarter: str | None = None
