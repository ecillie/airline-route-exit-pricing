"""Expand inclusive period ranges for month, quarter and year sources."""

import re
from typing import Literal

Kind = Literal["month", "quarter", "year"]

_PATTERNS: dict[str, re.Pattern[str]] = {
    "month": re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$"),
    "quarter": re.compile(r"^(\d{4})Q([1-4])$"),
    "year": re.compile(r"^(\d{4})()$"),
}


def _index(kind: Kind, period: str) -> int:
    match = _PATTERNS[kind].match(period)
    if match is None:
        raise ValueError(f"Malformed {kind} period {period!r}")
    year = int(match.group(1))
    if kind == "year":
        return year
    return year * (12 if kind == "month" else 4) + int(match.group(2)) - 1


def _label(kind: Kind, index: int) -> str:
    if kind == "year":
        return f"{index:04d}"
    per_year = 12 if kind == "month" else 4
    year, offset = divmod(index, per_year)
    if kind == "month":
        return f"{year:04d}-{offset + 1:02d}"
    return f"{year:04d}Q{offset + 1}"


def expand(kind: Kind, start: str, end: str) -> list[str]:
    """Return every period from ``start`` to ``end`` inclusive."""
    first, last = _index(kind, start), _index(kind, end)
    if first > last:
        raise ValueError(f"Reversed {kind} range {start!r} to {end!r}")
    return [_label(kind, i) for i in range(first, last + 1)]


def resolve(kind: Kind, default: tuple[str, str], override: tuple[str, str] | None) -> list[str]:
    """Expand ``override`` when given, otherwise ``default``."""
    start, end = default if override is None else override
    return expand(kind, start, end)
