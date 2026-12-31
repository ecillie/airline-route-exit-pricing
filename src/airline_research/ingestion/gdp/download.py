"""Download quarterly GDP as published on a given date and keep it as one typed Parquet file."""

import hashlib
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import requests

from ...util.paths import raw_dir
from ..common.fred import fetch_series, series_url
from ..common.manifest import missing_periods, read_manifest, record_period
from .schema import GDP_SCHEMA

SERIES_ID = "GDP"
DEFAULT_AS_OF = "2025-12-01"
# 2021Q3 is included so that growth can be computed for 2021Q4.
QUARTERS = (
    "2021-07-01",
    "2021-10-01",
    "2022-01-01",
    "2022-04-01",
    "2022-07-01",
    "2022-10-01",
    "2023-01-01",
    "2023-04-01",
    "2023-07-01",
    "2023-10-01",
)
PERIOD = "gdp"
DOWNLOAD_COMMAND = "uv run airline-research ingest --only gdp"


class _HashingSession(requests.Session):
    """Send requests through ``session`` and keep the SHA-256 of the last response body."""

    def __init__(self, session: requests.Session) -> None:
        super().__init__()
        self._session = session
        self.sha256 = ""

    def get(self, url, **kwargs):
        response = self._session.get(url, **kwargs)
        self.sha256 = hashlib.sha256(response.content).hexdigest()
        return response


def source_url(as_of: str = DEFAULT_AS_OF) -> str:
    """The address recorded for GDP as published on ``as_of``."""
    return series_url(SERIES_ID, as_of)


def download_gdp(
    folder: Path | None = None,
    *,
    as_of: str = DEFAULT_AS_OF,
    session: requests.Session | None = None,
) -> list[str]:
    """Fetch GDP as published on ``as_of`` unless the recorded file already holds that date.

    Returns ``["gdp"]`` when it fetched and ``[]`` when the recorded file was kept. A file for
    another date replaces the recorded one only once the new response has passed its checks.
    """
    target = folder if folder is not None else raw_dir() / "gdp"
    url = source_url(as_of)
    if not missing_periods(target, [PERIOD]) and read_manifest(target)[PERIOD].url == url:
        return []

    hashing = _HashingSession(session or requests.Session())
    frame = fetch_series(hashing, SERIES_ID, QUARTERS, as_of=as_of)
    table = pa.Table.from_pandas(
        frame.rename(columns={"value": "gdp"}), schema=GDP_SCHEMA, preserve_index=False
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
            url=url,
            downloaded_at=datetime.now(UTC).isoformat(timespec="seconds"),
            source_sha256=hashing.sha256,
        )
    return [PERIOD]
