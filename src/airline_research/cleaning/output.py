"""Write and read the topic folders' final prep tables under the cleaned data folder."""

from pathlib import Path

import pandas as pd

from ..util import parquet_tables
from ..util.paths import cleaned_dir


def write_table(
    frame: pd.DataFrame, topic: str, table: str, *, base_dir: Path | None = None
) -> Path:
    """Replace ``<base_dir>/<topic>/<table>.parquet`` with ``frame`` and return its path.

    ``base_dir`` defaults to ``cleaned_dir()``. See ``util.parquet_tables.write_table``.
    """
    return parquet_tables.write_table(frame, topic, table, base_dir=_base_dir(base_dir))


def read_table(topic: str, table: str, *, base_dir: Path | None = None) -> pd.DataFrame:
    """Return the frame ``write_table`` stored for ``topic`` and ``table``."""
    return parquet_tables.read_table(topic, table, base_dir=_base_dir(base_dir))


def _base_dir(base_dir: Path | None) -> Path:
    return cleaned_dir() if base_dir is None else base_dir
