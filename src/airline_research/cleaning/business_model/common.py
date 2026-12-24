"""Source selection, column access and filters shared by the carrier-year summaries."""

from collections.abc import Sequence
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pandas as pd

from ...ingestion.common.manifest import read_manifest

DEFAULT_CARRIER_NAMES = MappingProxyType(
    {
        "AA": "American Airlines",
        "AS": "Alaska Airlines",
        "B6": "JetBlue Airways",
        "DL": "Delta Air Lines",
        "F9": "Frontier Airlines",
        "G4": "Allegiant Air",
        "HA": "Hawaiian Airlines",
        "MX": "Breeze Airways",
        "NK": "Spirit Airlines",
        "OO": "SkyWest Airlines",
        "SY": "Sun Country Airlines",
        "UA": "United Airlines",
        "WN": "Southwest Airlines",
    }
)


def _manifest_years(folder: Path, start_year: int | None, end_year: int | None) -> list[str]:
    return [
        year
        for year in sorted(read_manifest(folder))
        if (start_year is None or int(year) >= start_year)
        and (end_year is None or int(year) <= end_year)
    ]


def manifest_sources(
    inputs: Sequence[str | Path] | None, start_year: int | None, end_year: int | None
) -> list[tuple[Path, str]]:
    folders = [Path(value).expanduser() for value in inputs or ()]
    return [
        (folder, year)
        for folder in folders
        for year in _manifest_years(folder, start_year, end_year)
    ]


def first_column(frame: pd.DataFrame, aliases: Sequence[str]) -> str | None:
    return next((column for column in aliases if column in frame.columns), None)


def numeric(frame: pd.DataFrame, aliases: Sequence[str], default: float = np.nan) -> pd.Series:
    column = first_column(frame, aliases)
    if column is None:
        return pd.Series(default, index=frame.index, dtype=float)
    return pd.to_numeric(frame[column], errors="coerce")


def carrier_name(frame: pd.DataFrame, carrier: pd.Series) -> pd.Series:
    names = frame["carrier_name"].astype("string").str.strip()
    return names.where(names.notna() & names.ne(""), carrier.map(DEFAULT_CARRIER_NAMES))


def year_filter(
    frame: pd.DataFrame,
    *,
    start_year: int | None,
    end_year: int | None,
) -> tuple[pd.DataFrame, pd.Series]:
    if "year" not in frame:
        raise ValueError("Input file is missing year.")
    year = pd.to_numeric(frame["year"], errors="coerce").astype("Int64")
    keep = year.notna()
    if start_year is not None:
        keep &= year >= start_year
    if end_year is not None:
        keep &= year <= end_year
    return frame.loc[keep].copy(), year.loc[keep].astype(int)


def carrier_filter(frame: pd.DataFrame, carriers: set[str] | None) -> pd.DataFrame:
    if carriers is None:
        return frame
    return frame[frame["carrier"].isin(carriers)].copy()
