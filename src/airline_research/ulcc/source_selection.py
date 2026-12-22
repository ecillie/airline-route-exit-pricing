"""Select quarterly input files without reading excluded sources."""

import re
from pathlib import Path

import pandas as pd

from ..ingestion.common.manifest import read_manifest


def quarter_from_filename(path: Path) -> pd.Period | None:
    match = re.search(r"(20\d{2})[^0-9]?[Qq]([1-4])", path.name)
    if match:
        period = pd.Period(f"{match.group(1)}Q{match.group(2)}", freq="Q")
        return period if isinstance(period, pd.Period) else None
    return None


def db1b_periods_in_range(folder: Path, start: str | None, end: str | None) -> list[str]:
    """Return the recorded DB1B quarters of ``folder`` inside the inclusive range, oldest first."""
    first = str(pd.Period(start, freq="Q")) if start else ""
    last = str(pd.Period(end, freq="Q")) if end else "9999Q4"
    selected = [period for period in sorted(read_manifest(folder)) if first <= period <= last]
    if not selected:
        raise FileNotFoundError(f"No db1b quarters in {folder} overlap the requested period.")
    return selected


def t100_years_in_range(folder: Path, start: str | None, end: str | None) -> list[str]:
    """Return the recorded T-100 years of ``folder`` overlapping the quarter range, oldest first."""
    first = str(pd.Period(start, freq="Q").year) if start else ""
    last = str(pd.Period(end, freq="Q").year) if end else "9999"
    selected = [year for year in sorted(read_manifest(folder)) if first <= year <= last]
    if not selected:
        raise FileNotFoundError(f"No t100 years in {folder} overlap the requested period.")
    return selected
