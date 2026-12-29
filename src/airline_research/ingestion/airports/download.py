"""Download the BTS airports master coordinate table and keep it as one typed Parquet file."""

import tempfile
from pathlib import Path

import requests

from ...util.paths import raw_dir
from ..common.bts import webform_state
from ..common.ingest import CHUNK_BYTES, ingest_periods
from ..common.manifest import read_manifest, record_period
from .schema import HEADER, MASTER_SCHEMA

FORM_URL = "https://www.transtats.bts.gov/DL_SelectFields.aspx"
PARAMS = {"gnoyr_VQ": "FLL", "QO_fu146_anzr": ""}
USER_AGENT = "EconResearch-AirportLocations/1.0 (BTS public data)"
PERIOD = "master"
DOWNLOAD_COMMAND = "uv run airline-research ingest --only airports"


def download_master(
    folder: Path | None = None,
    *,
    refresh: bool = False,
    session: requests.Session | None = None,
) -> list[str]:
    """Fetch the master table when it is not recorded, or always when ``refresh``.

    Returns ``["master"]`` when it fetched and ``[]`` when the recorded file was kept. A refresh
    replaces the file and its manifest entry only once the new download has converted.
    """
    target = folder if folder is not None else raw_dir() / "airports"
    http = session or requests.Session()
    http.headers.update({"User-Agent": USER_AGENT})

    def fetch(period: str, zip_path: Path) -> str:
        landing = http.get(FORM_URL, params=PARAMS, timeout=(30, 180))
        landing.raise_for_status()
        payload = webform_state(landing.text, form_name="BTS master coordinate form")
        payload.update(
            {
                "__EVENTTARGET": "",
                "__EVENTARGUMENT": "",
                "__LASTFOCUS": "",
                "txtSearch": "",
                "btnDownload": "Download",
                "cboGeography": "All",
                "cboYear": "All",
                "cboPeriod": "All",
                **dict.fromkeys(HEADER, "on"),
            }
        )
        with http.post(
            FORM_URL,
            params=PARAMS,
            data=payload,
            headers={"Referer": landing.url},
            stream=True,
            timeout=(30, 900),
        ) as response:
            response.raise_for_status()
            with zip_path.open("wb") as handle:
                for chunk in response.iter_content(CHUNK_BYTES):
                    handle.write(chunk)
        return FORM_URL

    if not refresh or PERIOD not in read_manifest(target):
        return ingest_periods(target, [PERIOD], schema=MASTER_SCHEMA, fetch=fetch)

    with tempfile.TemporaryDirectory(dir=target, prefix=".refresh-") as scratch:
        staging = Path(scratch)
        ingest_periods(staging, [PERIOD], schema=MASTER_SCHEMA, fetch=fetch)
        fresh = read_manifest(staging)[PERIOD]
        record_period(
            target,
            PERIOD,
            staging / fresh.file,
            rows=fresh.rows,
            url=fresh.url,
            downloaded_at=fresh.downloaded_at,
            source_sha256=fresh.source_sha256,
        )
    return [PERIOD]
