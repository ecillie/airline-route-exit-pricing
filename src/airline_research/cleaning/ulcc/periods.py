"""Select the ingested periods a quarter range needs, and keep the rows inside it."""

from pathlib import Path

import pandas as pd

from ...ingestion.common.manifest import read_manifest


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


def quarters(frame: pd.DataFrame) -> pd.Series:
    """Return each row's calendar quarter from its ``year`` and ``quarter`` columns."""
    year = pd.to_numeric(frame["year"], errors="coerce").astype("Int64")
    quarter = pd.to_numeric(frame["quarter"], errors="coerce").astype("Int64")
    return pd.Series(
        pd.PeriodIndex(year.astype(str) + "Q" + quarter.astype(str), freq="Q"),
        index=frame.index,
    )


def filter_quarters(frame: pd.DataFrame, start: str | None, end: str | None) -> pd.DataFrame:
    keep = pd.Series(True, index=frame.index)
    if start:
        keep &= frame["quarter"] >= pd.Period(start, freq="Q")
    if end:
        keep &= frame["quarter"] <= pd.Period(end, freq="Q")
    return frame.loc[keep].copy()
