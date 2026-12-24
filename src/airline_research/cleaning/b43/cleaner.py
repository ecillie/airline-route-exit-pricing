"""B-43 cleaner: ingested rows and types under cleaned column names."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ...ingestion.b43 import B43_SCHEMA, read_b43

_SNAKE_CASE = {
    "YEAR": "year",
    "UNIQUE_CARRIER_NAME": "carrier_name",
    "TAIL_NUMBER": "tail_number",
    "AIRCRAFT_STATUS": "aircraft_status",
    "OPERATING_STATUS": "operating_status",
    "MANUFACTURER": "manufacturer",
    "AIRCRAFT_TYPE": "aircraft_type",
    "MODEL": "model",
    "UNIQUE_CARRIER": "carrier",
}
# Keyed by the schema so that a column added there cannot pass through under its BTS name.
_CLEANED = {name: _SNAKE_CASE[name] for name in B43_SCHEMA.names}
_BTS = {cleaned: name for name, cleaned in _CLEANED.items()}


def load_b43(folder: Path, period: str, *, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return all rows of one ingested year, with only ``columns`` (cleaned names) if given."""
    wanted = None
    if columns is not None:
        unknown = [name for name in columns if name not in _BTS]
        if unknown:
            raise ValueError(f"Unknown B-43 columns: {unknown}")
        wanted = [_BTS[name] for name in columns]
    return read_b43(folder, [period], wanted).rename(columns=_CLEANED)
