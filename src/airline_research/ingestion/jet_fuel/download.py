"""Download the current monthly jet fuel price index and keep it as one typed Parquet file."""

import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import requests

from ...util.paths import raw_dir
from ..common.fred import fetch_series, series_url
from ..common.manifest import missing_periods, record_period
from .schema import JET_FUEL_SCHEMA

SERIES_ID = "WPU057203"
MONTHS = tuple(
    f"{year}-{month:02d}-01"
    for year in (2021, 2022, 2023)
    for month in range(1, 13)
    if (year, month) >= (2021, 10)
)
PERIOD = "jet_fuel"
DOWNLOAD_COMMAND = "uv run airline-research ingest --only jet_fuel"


def download_jet_fuel(
    folder: Path | None = None,
    *,
    session: requests.Session | None = None,
) -> list[str]:
    """Fetch the current index values for 2021Q4 to 2023Q4 unless the recorded file is intact.

    Returns ``["jet_fuel"]`` when it fetched and ``[]`` when the recorded file was kept. Nothing
    is written unless the response has passed its checks.
    """
    target = folder if folder is not None else raw_dir() / "jet_fuel"
    if not missing_periods(target, [PERIOD]):
        return []

    frame = fetch_series(session or requests.Session(), SERIES_ID, MONTHS)
    table = pa.Table.from_pandas(
        frame.rename(columns={"value": "jet_fuel_price"}),
        schema=JET_FUEL_SCHEMA,
        preserve_index=False,
    )
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target, prefix=".stage-") as stage:
        staged = Path(stage) / f"{PERIOD}.parquet"
        pq.write_table(table, staged, compression="zstd")
        record_period(
            target,
            PERIOD,
            staged,
            rows=table.num_rows,
            url=series_url(SERIES_ID),
            downloaded_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )
    return [PERIOD]
