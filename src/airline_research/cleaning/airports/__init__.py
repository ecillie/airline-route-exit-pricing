"""Airports master coordinate cleaner: ingested rows and types under cleaned column names."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ...ingestion.airports import MASTER_SCHEMA, read_master

_CLEANED = {name: name.lower() for name in MASTER_SCHEMA.names}
_BTS = {cleaned: name for name, cleaned in _CLEANED.items()}


def load_airports(folder: Path, *, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return all rows of the ingested master, with only ``columns`` (cleaned names) if given."""
    wanted = None
    if columns is not None:
        unknown = [name for name in columns if name not in _BTS]
        if unknown:
            raise ValueError(f"Unknown airports columns: {unknown}")
        wanted = [_BTS[name] for name in columns]
    return read_master(folder, wanted).rename(columns=_CLEANED)
