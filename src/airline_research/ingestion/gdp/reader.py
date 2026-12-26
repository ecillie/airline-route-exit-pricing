"""Read the recorded quarterly GDP back as one frame."""

from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from ..common.manifest import read_manifest
from .download import DOWNLOAD_COMMAND, PERIOD


def read_gdp(folder: Path) -> pd.DataFrame:
    """Return ``observation_date`` (first day of the quarter) and ``gdp`` as published."""
    record = read_manifest(folder).get(PERIOD)
    if record is None:
        raise ValueError(f"GDP is not in the manifest of {folder}; run {DOWNLOAD_COMMAND}")
    return pq.read_table(folder / record.file).to_pandas()
