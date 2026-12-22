"""Download Marketing Carrier On-Time months and keep each as one typed Parquet file."""

from pathlib import Path

import requests

from ...util.paths import raw_dir
from ..common.bts import webform_state
from ..common.ingest import CHUNK_BYTES, ingest_periods
from ..common.periods import resolve
from .schema import HEADER, ON_TIME_SCHEMA

FORM_URL = "https://www.transtats.bts.gov/DL_SelectFields.aspx"
PARAMS = {"QO_fu146_anzr": "b0-gvzr", "gnoyr_VQ": "FGK"}
DEFAULT_RANGE = ("2021-01", "2025-12")


def download_on_time(
    folder: Path | None = None,
    *,
    start: str | None = None,
    end: str | None = None,
    session: requests.Session | None = None,
) -> list[str]:
    """Fetch each wanted month missing from the manifest; return the periods fetched."""
    target = folder if folder is not None else raw_dir() / "on_time"
    override = (
        None
        if start is None and end is None
        else (start or DEFAULT_RANGE[0], end or DEFAULT_RANGE[1])
    )
    wanted = resolve("month", DEFAULT_RANGE, override)
    http = session or requests.Session()

    def fetch(period: str, zip_path: Path) -> str:
        year, month = period.split("-")
        landing = http.get(FORM_URL, params=PARAMS, timeout=(30, 120))
        landing.raise_for_status()
        payload = webform_state(landing.text, form_name="BTS on_time form")
        payload.update(
            {
                "__EVENTTARGET": "",
                "__EVENTARGUMENT": "",
                "__LASTFOCUS": "",
                "txtSearch": "",
                "btnDownload": "Download",
                "cboGeography": "All",
                "cboYear": str(int(year)),
                "cboPeriod": str(int(month)),
                **dict.fromkeys(HEADER, "on"),
            }
        )
        with http.post(
            FORM_URL,
            params=PARAMS,
            data=payload,
            headers={"Referer": landing.url},
            stream=True,
            timeout=(30, 1800),
        ) as response:
            response.raise_for_status()
            with zip_path.open("wb") as handle:
                for chunk in response.iter_content(CHUNK_BYTES):
                    handle.write(chunk)
        return FORM_URL

    return ingest_periods(target, wanted, schema=ON_TIME_SCHEMA, fetch=fetch, ignore_columns=())
