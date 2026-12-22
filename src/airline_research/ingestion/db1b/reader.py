"""Read recorded DB1B Market quarters back as one frame."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from ..common.manifest import read_manifest
from .schema import DB1B_SCHEMA


def read_db1b(
    folder: Path, periods: Sequence[str], columns: Sequence[str] | None = None
) -> pd.DataFrame:
    """Return the given quarters concatenated, with only ``columns`` when given."""
    records = read_manifest(folder)
    absent = [period for period in periods if period not in records]
    if absent:
        raise ValueError(f"Periods not in the manifest of {folder}: {absent}")
    wanted = None if columns is None else list(columns)
    frames = [
        pq.read_table(folder / records[period].file, columns=wanted).to_pandas()
        for period in periods
    ]
    if not frames:
        empty = DB1B_SCHEMA.empty_table()
        return (empty if wanted is None else empty.select(wanted)).to_pandas()
    return pd.concat(frames, ignore_index=True)
