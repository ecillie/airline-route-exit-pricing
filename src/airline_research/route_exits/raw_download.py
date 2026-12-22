"""Acquire unmanaged BTS marketing-carrier archives."""

from pathlib import Path

import requests

from ..ingestion.common.bts import stream_response_to_zip, valid_zip, webform_state
from .config import MARKETING_FORM_PARAMS, MARKETING_FORM_URL


def download_raw_marketing_month(
    session: requests.Session, directory: Path, year: int, month: int
) -> None:
    destination = directory / f"Marketing_Carrier_On_Time_{year}_{month}.zip"
    if valid_zip(destination):
        print(f"Using existing {destination}")
        return
    print(f"Downloading BTS marketing/operator mapping for {year}-{month:02d} ...")
    landing = session.get(
        MARKETING_FORM_URL,
        params=MARKETING_FORM_PARAMS,
        timeout=(30, 180),
    )
    landing.raise_for_status()
    payload = webform_state(landing.text, form_name="BTS download form")
    payload.update(
        {
            "__EVENTTARGET": "",
            "__EVENTARGUMENT": "",
            "__LASTFOCUS": "",
            "txtSearch": "",
            "btnDownload": "Download",
            "cboGeography": "All",
            "cboYear": str(year),
            "cboPeriod": str(month),
            "YEAR": "on",
            "MONTH": "on",
            "MKT_UNIQUE_CARRIER": "on",
            "OP_UNIQUE_CARRIER": "on",
            "ORIGIN": "on",
            "DEST": "on",
            "CANCELLED": "on",
        }
    )
    response = session.post(
        MARKETING_FORM_URL,
        params=MARKETING_FORM_PARAMS,
        data=payload,
        headers={"Referer": landing.url},
        stream=True,
        timeout=(30, 900),
    )
    stream_response_to_zip(response, destination)
