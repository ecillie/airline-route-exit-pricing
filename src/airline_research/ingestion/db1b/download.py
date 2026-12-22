"""Download DB1B Market quarters and keep each as one typed Parquet file."""

from pathlib import Path

import requests

from ...util.paths import raw_dir
from ..common.ingest import http_get_to_file, ingest_periods
from ..common.periods import resolve
from .schema import DB1B_SCHEMA

URL = (
    "https://transtats.bts.gov/PREZIP/Origin_and_Destination_Survey_DB1BMarket_{year}_{quarter}.zip"
)
DEFAULT_RANGE = ("2021Q1", "2025Q2")


def download_db1b(
    folder: Path | None = None,
    *,
    start: str | None = None,
    end: str | None = None,
    session: requests.Session | None = None,
) -> list[str]:
    """Fetch each wanted quarter missing from the manifest; return the periods fetched."""
    target = folder if folder is not None else raw_dir() / "db1b"
    override = (
        None
        if start is None and end is None
        else (start or DEFAULT_RANGE[0], end or DEFAULT_RANGE[1])
    )
    wanted = resolve("quarter", DEFAULT_RANGE, override)
    http = session or requests.Session()

    def fetch(period: str, zip_path: Path) -> str:
        year, quarter = period.split("Q")
        url = URL.format(year=year, quarter=quarter)
        http_get_to_file(http, url, zip_path)
        return url

    return ingest_periods(target, wanted, schema=DB1B_SCHEMA, fetch=fetch, ignore_columns=("",))
