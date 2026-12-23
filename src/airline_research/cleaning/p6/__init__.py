"""Form 41 Schedule P-6 cleaner: ingested rows and types under cleaned column names."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ...ingestion.p6 import P6_SCHEMA, read_p6

_SNAKE_CASE = {
    "SALARIES_BENEFITS": "salaries_benefits",
    "UNIQUE_CARRIER": "carrier",
    "UNIQUE_CARRIER_NAME": "carrier_name",
    "UNIQUE_CARRIER_ENTITY": "unique_carrier_entity",
    "REGION": "region",
    "YEAR": "year",
    "QUARTER": "quarter",
}
# Keyed by the schema so that a column added there cannot pass through under its BTS name.
_CLEANED = {name: _SNAKE_CASE[name] for name in P6_SCHEMA.names}
_BTS = {cleaned: name for name, cleaned in _CLEANED.items()}


def load_p6(folder: Path, period: str, *, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return all rows of one ingested year, with only ``columns`` (cleaned names) if given."""
    wanted = None
    if columns is not None:
        unknown = [name for name in columns if name not in _BTS]
        if unknown:
            raise ValueError(f"Unknown P-6 columns: {unknown}")
        wanted = [_BTS[name] for name in columns]
    return read_p6(folder, [period], wanted).rename(columns=_CLEANED)
