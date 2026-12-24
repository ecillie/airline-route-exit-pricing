"""T-100 Domestic Segment cleaner: ingested rows and types under cleaned column names."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ...ingestion.t100 import T100_SCHEMA, read_t100

_RENAMED = {
    "UNIQUE_CARRIER": "carrier",
    "UNIQUE_CARRIER_NAME": "carrier_name",
    "CARRIER": "bts_carrier",
    "CARRIER_NAME": "bts_carrier_name",
}
_CLEANED = {name: _RENAMED.get(name, name.lower()) for name in T100_SCHEMA.names}
_BTS = {cleaned: name for name, cleaned in _CLEANED.items()}


def load_t100(folder: Path, period: str, *, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return every row of one ingested year, with only ``columns`` (cleaned names) when given."""
    wanted = None
    if columns is not None:
        unknown = [name for name in columns if name not in _BTS]
        if unknown:
            raise ValueError(f"Unknown T-100 columns: {unknown}")
        wanted = [_BTS[name] for name in columns]
    return read_t100(folder, [period], wanted).rename(columns=_CLEANED)
