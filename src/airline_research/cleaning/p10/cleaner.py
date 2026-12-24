"""P-10 cleaner: ingested rows and types under cleaned column names."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ...ingestion.p10 import P10_SCHEMA, read_p10

_SNAKE_CASE = {
    "YEAR": "year",
    "UNIQUE_CARRIER": "carrier",
    "UNIQUE_CARRIER_NAME": "carrier_name",
    "ENTITY": "entity",
    "PILOTS_COPILOTS": "pilots_copilots",
    "OTHER_FLT_PERS": "other_flt_pers",
    "TOTAL": "total",
}
# Keyed by the schema so that a column added there cannot pass through under its BTS name.
_CLEANED = {name: _SNAKE_CASE[name] for name in P10_SCHEMA.names}
_BTS = {cleaned: name for name, cleaned in _CLEANED.items()}


def load_p10(folder: Path, period: str, *, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return all rows of one ingested year, with only ``columns`` (cleaned names) if given."""
    wanted = None
    if columns is not None:
        unknown = [name for name in columns if name not in _BTS]
        if unknown:
            raise ValueError(f"Unknown P-10 columns: {unknown}")
        wanted = [_BTS[name] for name in columns]
    return read_p10(folder, [period], wanted).rename(columns=_CLEANED)
