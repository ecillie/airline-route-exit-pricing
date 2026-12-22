"""Download Form 41 Schedule P-6 years and keep each as one typed Parquet file."""

from pathlib import Path

import requests

from ...util.paths import raw_dir
from ..common.form41 import Form41Request, fetch_form41
from ..common.ingest import ingest_periods
from ..common.periods import resolve
from .schema import P6_SCHEMA

DEFAULT_RANGE = ("2021", "2025")
FIELDS = (
    "YEAR",
    "QUARTER",
    "UNIQUE_CARRIER",
    "UNIQUE_CARRIER_NAME",
    "REGION",
    "UNIQUE_CARRIER_ENTITY",
    "SALARIES_BENEFITS",
)
REQUEST = Form41Request(
    key="p6", form_code="FME", table_parameter="Nv4 Pn44vr4 Sv0n0pvny", fields=FIELDS
)


def download_p6(
    folder: Path | None = None,
    *,
    start: str | None = None,
    end: str | None = None,
    session: requests.Session | None = None,
) -> list[str]:
    """Fetch each wanted year missing from the manifest; return the periods fetched."""
    target = folder if folder is not None else raw_dir() / "p6"
    override = (
        None
        if start is None and end is None
        else (start or DEFAULT_RANGE[0], end or DEFAULT_RANGE[1])
    )
    wanted = resolve("year", DEFAULT_RANGE, override)
    http = session or requests.Session()

    def fetch(period: str, zip_path: Path) -> str:
        return fetch_form41(http, REQUEST, int(period), zip_path)

    return ingest_periods(target, wanted, schema=P6_SCHEMA, fetch=fetch)
