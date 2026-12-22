"""Read recorded On-Time months back as one frame."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from ..common.manifest import read_manifest
from .schema import ON_TIME_SCHEMA


def read_on_time(
    folder: Path, periods: Sequence[str], columns: Sequence[str] | None = None
) -> pd.DataFrame:
    """Return the given months concatenated, with only ``columns`` when given."""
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
        empty = ON_TIME_SCHEMA.empty_table()
        return (empty if wanted is None else empty.select(wanted)).to_pandas()
    return pd.concat(frames, ignore_index=True)
