"""Read recorded On-Time months back as one frame."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from ..common.manifest import read_manifest
from .schema import MARKETING_SCHEMA


def read_on_time(
    folder: Path, periods: Sequence[str], columns: Sequence[str] | None = None
) -> pd.DataFrame:
    """Return the given months concatenated, with only ``columns`` when given."""
    records = read_manifest(folder)
    absent = [period for period in periods if period not in records]
    if absent:
        raise ValueError(f"Periods not in the manifest of {folder}: {absent}")
    wanted = None if columns is None else list(columns)
    frames = [_read_month(folder / records[period].file, wanted) for period in periods]
    if not frames:
        empty = MARKETING_SCHEMA.empty_table()
        return (empty if wanted is None else empty.select(wanted)).to_pandas()
    return pd.concat(frames, ignore_index=True)


def _read_month(path: Path, columns: list[str] | None) -> pd.DataFrame:
    if columns is not None:
        names = set(pq.read_schema(path).names)
        lacking = [name for name in columns if name not in names]
        if lacking:
            raise ValueError(f"{path} has no column {', '.join(lacking)}")
    return pq.read_table(path, columns=columns).to_pandas()
