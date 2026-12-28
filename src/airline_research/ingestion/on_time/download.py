"""Download Marketing Carrier On-Time months and keep each as one typed Parquet file."""

import logging
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from datetime import date
from itertools import chain
from pathlib import Path

import requests

from ...util.paths import raw_dir
from ..common.ingest import CHUNK_BYTES, ingest_periods
from ..common.manifest import missing_periods, read_manifest
from ..common.periods import expand
from .schema import MARKETING_SCHEMA

logger = logging.getLogger(__name__)

URL = (
    "https://www.transtats.bts.gov/PREZIP/"
    "On_Time_Marketing_Carrier_On_Time_Performance_{series}_{year}_{month}.zip"
)
SERIES = "Beginning_January_2018"
# BTS put parentheses in the file names of these months.
PARENTHESISED_MONTHS = ("2023-12",)
FIRST_MONTH = "2021-01"
# BTS publishes a few months behind, so this many unpublished months in a row means the URL is
# wrong.
MAX_UNPUBLISHED = 12
ZIP_MAGIC = b"PK\x03\x04"


def _this_month() -> str:
    return date.today().strftime("%Y-%m")


def default_range() -> tuple[str, str]:
    """The first month kept and the current month, which BTS has not published yet."""
    return FIRST_MONTH, _this_month()


def _url(period: str) -> str:
    year, month = period.split("-")
    series = f"({SERIES})" if period in PARENTHESISED_MONTHS else SERIES
    return URL.format(series=series, year=year, month=int(month))


@contextmanager
def _open_zip(http: requests.Session, period: str) -> Generator[Iterator[bytes] | None]:
    """The chunks of the month's zip, or None when BTS answers 404; any other answer raises."""
    url = _url(period)
    with http.get(url, stream=True, timeout=(30, 1800)) as response:
        if response.status_code == 404:
            yield None
            return
        response.raise_for_status()
        chunks = response.iter_content(CHUNK_BYTES)
        head = b""
        for chunk in chunks:
            head += chunk
            if len(head) >= len(ZIP_MAGIC):
                break
        if not head.startswith(ZIP_MAGIC):
            raise RuntimeError(
                f"BTS answered status {response.status_code} without a zip for {url}"
            )
        yield chain([head], chunks)


def wanted_months(start: str | None = None, end: str | None = None) -> list[str]:
    """The months from ``start`` to ``end``, by default the whole range, none past this month."""
    first, current = default_range()
    months = expand("month", start or first, end or current)
    return [period for period in months if period <= current]


def published_months(http: requests.Session, missing: list[str], recorded: str) -> list[str]:
    """Those of ``missing`` (oldest first) up to the newest month BTS has published.

    Months are asked about newest first. None up to ``recorded``, the newest month already kept
    ("" when there is none), is asked about, because BTS had already published those.
    """
    unsure = [period for period in missing if period > recorded]
    for count, period in enumerate(reversed(unsure), start=1):
        with _open_zip(http, period) as chunks:
            if chunks is not None:
                return [wanted for wanted in missing if wanted <= period]
        logger.debug("BTS has not published %s", period)
        if count == MAX_UNPUBLISHED:
            raise RuntimeError(
                f"BTS answered 404 for {count} months in a row, back to {period}: {_url(period)}"
            )
    return [period for period in missing if period <= recorded]


def download_months(folder: Path, months: list[str], http: requests.Session) -> list[str]:
    """Save each of ``months`` missing from the manifest of ``folder``; return those fetched.

    A month BTS does not have raises ``RuntimeError``.
    """

    def fetch(period: str, zip_path: Path) -> str:
        with _open_zip(http, period) as chunks:
            if chunks is None:
                raise RuntimeError(
                    f"BTS no longer has the published month {period}: {_url(period)}"
                )
            with zip_path.open("wb") as handle:
                for chunk in chunks:
                    handle.write(chunk)
        return _url(period)

    # The trailing comma on every row of the BTS file makes a column with no name.
    return ingest_periods(
        folder,
        months,
        schema=MARKETING_SCHEMA,
        fetch=fetch,
        ignore_columns=("",),
    )


def download_on_time(
    folder: Path | None = None,
    *,
    start: str | None = None,
    end: str | None = None,
    session: requests.Session | None = None,
) -> list[str]:
    """Fetch each wanted month missing from the manifest; return the periods fetched.

    The range ends at ``end`` or at the newest month BTS has published, whichever is earlier.
    """
    target = folder if folder is not None else raw_dir() / "on_time"
    missing = missing_periods(target, wanted_months(start, end))
    http = session or requests.Session()
    recorded = max(read_manifest(target), default="")
    return download_months(target, published_months(http, missing, recorded), http)
