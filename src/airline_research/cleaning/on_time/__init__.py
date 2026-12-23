"""Marketing Carrier On-Time cleaner: ingested rows and types under cleaned column names."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ...ingestion.on_time import ON_TIME_SCHEMA, read_on_time

_RENAMED = {
    "MKT_UNIQUE_CARRIER": "marketing_carrier",
    "OP_UNIQUE_CARRIER": "operating_carrier",
}
_CLEANED = {name: _RENAMED.get(name, name.lower()) for name in ON_TIME_SCHEMA.names}
_BTS = {cleaned: name for name, cleaned in _CLEANED.items()}


def load_ontime(folder: Path, period: str, *, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return every row of one ingested month, with only ``columns`` (cleaned names) when given."""
    wanted = None
    if columns is not None:
        unknown = [name for name in columns if name not in _BTS]
        if unknown:
            raise ValueError(f"Unknown On-Time columns: {unknown}")
        wanted = [_BTS[name] for name in columns]
    return read_on_time(folder, [period], wanted).rename(columns=_CLEANED)
