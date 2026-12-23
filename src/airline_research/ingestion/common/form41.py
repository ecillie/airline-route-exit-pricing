"""Fetch one BTS Form 41 table for one year through the DL_SelectFields web form."""

import zipfile
from dataclasses import dataclass
from pathlib import Path

import requests

from .bts import webform_state

FORM_URL = "https://www.transtats.bts.gov/DL_SelectFields.aspx"
CHUNK_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class Form41Request:
    key: str
    form_code: str
    table_parameter: str
    fields: tuple[str, ...]


def fetch_form41(
    session: requests.Session, request: Form41Request, year: int, destination: Path
) -> str:
    """Download the all-periods archive for ``year`` to ``destination``; return the form URL."""
    params = {"QO_fu146_anzr": request.table_parameter, "gnoyr_VQ": request.form_code}
    landing = session.get(FORM_URL, params=params, timeout=(30, 180))
    landing.raise_for_status()
    payload = webform_state(landing.text, form_name=f"BTS {request.key} form")
    payload.update(
        {
            "__EVENTTARGET": "",
            "__EVENTARGUMENT": "",
            "__LASTFOCUS": "",
            "txtSearch": "",
            "btnDownload": "Download",
            "cboGeography": "All",
            "cboYear": str(year),
            "cboPeriod": "All",
            **{field: "on" for field in request.fields},
        }
    )
    with session.post(
        FORM_URL,
        params=params,
        data=payload,
        headers={"Referer": landing.url},
        stream=True,
        timeout=(30, 1800),
    ) as response:
        response.raise_for_status()
        try:
            with destination.open("wb") as handle:
                for chunk in response.iter_content(CHUNK_BYTES):
                    handle.write(chunk)
            if not zipfile.is_zipfile(destination):
                raise RuntimeError(
                    f"BTS returned something other than a zip for {request.key} {year}"
                )
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
    return FORM_URL
