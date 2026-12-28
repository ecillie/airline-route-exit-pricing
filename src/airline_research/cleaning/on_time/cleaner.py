"""Marketing Carrier On-Time cleaner: ingested rows under cleaned column names."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ...ingestion.on_time import read_on_time

# Cleaned name to the file's name; see docs/shared-raw-data.md.
_FILE_NAMES = {
    "year": "Year",
    "month": "Month",
    "marketing_carrier": "Marketing_Airline_Network",
    "operating_carrier": "Operating_Airline",
    "origin": "Origin",
    "dest": "Dest",
    "dep_delay_new": "DepDelayMinutes",
    "dep_del15": "DepDel15",
    "arr_delay_new": "ArrDelayMinutes",
    "arr_del15": "ArrDel15",
    "cancelled": "Cancelled",
    "diverted": "Diverted",
}
_CLEANED = {name: cleaned for cleaned, name in _FILE_NAMES.items()}


def load_ontime(folder: Path, period: str, *, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return every row of one ingested month, with only ``columns`` (cleaned names) when given."""
    wanted = list(_FILE_NAMES) if columns is None else list(columns)
    unknown = [name for name in wanted if name not in _FILE_NAMES]
    if unknown:
        raise ValueError(f"Unknown On-Time columns: {unknown}")
    frame = read_on_time(folder, [period], [_FILE_NAMES[name] for name in wanted])
    frame = frame.rename(columns=_CLEANED)
    # The file holds year and month as int64. A column with nulls is read as float64.
    return frame.astype(
        {
            name: "int32"
            for name in ("year", "month")
            if name in frame and frame[name].dtype == "int64"
        }
    )
