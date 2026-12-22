"""Read the recorded airports master coordinate back as one frame."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from ..common.manifest import read_manifest
from .download import DOWNLOAD_COMMAND, PERIOD


def read_master(folder: Path, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return the master coordinate table, with only ``columns`` when given."""
    record = read_manifest(folder).get(PERIOD)
    if record is None:
        raise ValueError(
            f"The airports master is not in the manifest of {folder}; run {DOWNLOAD_COMMAND}"
        )
    wanted = None if columns is None else list(columns)
    return pq.read_table(folder / record.file, columns=wanted).to_pandas()
