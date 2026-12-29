"""Read the typed CBD distances back, refusing a missing or stale Parquet.

A CSV that is present must be the one that was ingested. Without it, as after a restore from the
volume, the Parquet must match the manifest's SHA-256.
"""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from ..common.manifest import _sha256, read_manifest
from .schema import PERIOD

INGEST_COMMAND = "uv run airline-research ingest --only custom"


def read_custom(folder: Path, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return the CBD distances, with only ``columns`` when given."""
    record = read_manifest(folder).get(PERIOD)
    if record is None:
        raise ValueError(f"{PERIOD} is not in the manifest of {folder}; run {INGEST_COMMAND}")
    csv_path = folder / record.url
    parquet_path = folder / record.file
    if csv_path.is_file():
        if _sha256(csv_path) != record.source_sha256:
            raise ValueError(f"{csv_path} changed since it was ingested; run {INGEST_COMMAND}")
    elif not parquet_path.is_file() or _sha256(parquet_path) != record.sha256:
        raise ValueError(
            f"{parquet_path} is missing or damaged and there is no {csv_path}; "
            f"restore one of them and run {INGEST_COMMAND}"
        )
    wanted = None if columns is None else list(columns)
    return pq.read_table(parquet_path, columns=wanted).to_pandas()
