"""Acquire unmanaged BTS T-100 Domestic Segment archives."""

from pathlib import Path

import requests

from ..ingestion.common.bts import stream_response_to_zip, valid_zip, webform_state

T100_FORM_URL = "https://www.transtats.bts.gov/DL_SelectFields.aspx"


def download_raw_t100_year(session: requests.Session, directory: Path, year: int) -> None:
    destination = directory / f"T100_Domestic_Segment_{year}.zip"
    if valid_zip(destination):
        print(f"Using existing {destination}")
        return
    params = {"gnoyr_VQ": "FIM", "QO_fu146_anzr": "Nv4%Pn44vr45"}
    print(f"Requesting T-100 Domestic Segment {year} ...", flush=True)
    landing = session.get(
        T100_FORM_URL,
        params=params,
        timeout=(30, 120),
    )
    landing.raise_for_status()
    payload = webform_state(landing.text, form_name="BTS T-100 form")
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
            "chkAllVars": "on",
            "UNIQUE_CARRIER": "on",
            "UNIQUE_CARRIER_NAME": "on",
            "ORIGIN_AIRPORT_ID": "on",
            "ORIGIN": "on",
            "DEST_AIRPORT_ID": "on",
            "DEST": "on",
            "MONTH": "on",
        }
    )
    response = session.post(
        T100_FORM_URL,
        params=params,
        data=payload,
        headers={"Referer": landing.url},
        stream=True,
        timeout=(30, 1800),
    )
    stream_response_to_zip(response, destination)
