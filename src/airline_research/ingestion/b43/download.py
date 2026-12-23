"""Download Form 41 Schedule B-43 years and keep each as one typed Parquet file."""

from pathlib import Path

import requests

from ...util.paths import raw_dir
from ..common.form41 import Form41Request, fetch_form41
from ..common.ingest import ingest_periods
from ..common.periods import resolve
from .schema import B43_SCHEMA

DEFAULT_RANGE = ("2021", "2025")
FIELDS = (
    "YEAR",
    "UNIQUE_CARRIER",
    "UNIQUE_CARRIER_NAME",
    "TAIL_NUMBER",
    "AIRCRAFT_STATUS",
    "OPERATING_STATUS",
    "MANUFACTURER",
    "AIRCRAFT_TYPE",
    "MODEL",
)
REQUEST = Form41Request(
    key="b43", form_code="GEH", table_parameter="Nv4 Pn44vr4 Sv0n0pvny", fields=FIELDS
)


def download_b43(
    folder: Path | None = None,
    *,
    start: str | None = None,
    end: str | None = None,
    session: requests.Session | None = None,
) -> list[str]:
    """Fetch each wanted year missing from the manifest; return the periods fetched."""
    target = folder if folder is not None else raw_dir() / "b43"
    override = (
        None
        if start is None and end is None
        else (start or DEFAULT_RANGE[0], end or DEFAULT_RANGE[1])
    )
    wanted = resolve("year", DEFAULT_RANGE, override)
    http = session or requests.Session()

    def fetch(period: str, zip_path: Path) -> str:
        return fetch_form41(http, REQUEST, int(period), zip_path)

    return ingest_periods(target, wanted, schema=B43_SCHEMA, fetch=fetch)
