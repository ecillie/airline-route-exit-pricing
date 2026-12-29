"""Download T-100 Domestic Market years and keep each as one typed Parquet file."""

from pathlib import Path

import requests

from ...util.paths import raw_dir
from ..common.bts import webform_state
from ..common.ingest import CHUNK_BYTES, ingest_periods
from ..common.periods import resolve
from .schema import T100_MARK_SCHEMA

FORM_URL = "https://www.transtats.bts.gov/DL_SelectFields.aspx"
PARAMS = {"gnoyr_VQ": "FIL", "QO_fu146_anzr": "Nv4%Pn44vr45"}
DEFAULT_RANGE = ("2021", "2023")


def download_t100_mark(
    folder: Path | None = None,
    *,
    start: str | None = None,
    end: str | None = None,
    session: requests.Session | None = None,
) -> list[str]:
    """Fetch each wanted year missing from the manifest; return the periods fetched."""
    target = folder if folder is not None else raw_dir() / "t100_mark"
    override = (
        None
        if start is None and end is None
        else (start or DEFAULT_RANGE[0], end or DEFAULT_RANGE[1])
    )
    wanted = resolve("year", DEFAULT_RANGE, override)
    http = session or requests.Session()

    def fetch(period: str, zip_path: Path) -> str:
        landing = http.get(FORM_URL, params=PARAMS, timeout=(30, 120))
        landing.raise_for_status()
        payload = webform_state(landing.text, form_name="BTS T-100 Market form")
        payload.update(
            {
                "__EVENTTARGET": "",
                "__EVENTARGUMENT": "",
                "__LASTFOCUS": "",
                "txtSearch": "",
                "btnDownload": "Download",
                "cboGeography": "All",
                "cboYear": period,
                "cboPeriod": "All",
                "chkAllVars": "on",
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

    return ingest_periods(target, wanted, schema=T100_MARK_SCHEMA, fetch=fetch)
