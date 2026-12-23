"""CBD distances cleaner: ingested rows and types, whose column names are already clean."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ...ingestion.custom import CBD_SCHEMA, read_custom


def load_cbd_distances(folder: Path, *, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return all rows of the ingested CBD distances, with only ``columns`` if given."""
    if columns is not None:
        unknown = [name for name in columns if name not in CBD_SCHEMA.names]
        if unknown:
            raise ValueError(f"Unknown CBD distance columns: {unknown}")
    return read_custom(folder, columns)
