"""Read the typed CBD distances back, refusing a missing or stale Parquet."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from ..common.manifest import _sha256, read_manifest
from .schema import PERIOD

INGEST_COMMAND = "airline_research.ingestion.custom.ingest_custom(csv_path, folder)"


def read_custom(folder: Path, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return the CBD distances, with only ``columns`` when given."""
    record = read_manifest(folder).get(PERIOD)
    if record is None:
        raise ValueError(f"{PERIOD} is not in the manifest of {folder}; run {INGEST_COMMAND}")
    csv_path = folder / record.url
    if not csv_path.is_file():
        raise ValueError(f"{csv_path} is missing; restore it and run {INGEST_COMMAND}")
    if _sha256(csv_path) != record.source_sha256:
        raise ValueError(f"{csv_path} changed since it was ingested; run {INGEST_COMMAND}")
    wanted = None if columns is None else list(columns)
    return pq.read_table(folder / record.file, columns=wanted).to_pandas()
