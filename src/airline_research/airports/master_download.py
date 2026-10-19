"""Acquire and validate the BTS Master Coordinate archive."""

import html
import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import requests

BTS_FORM_URL = "https://www.transtats.bts.gov/DL_SelectFields.aspx"
MASTER_FIELDS = (
    "AIRPORT_SEQ_ID",
    "AIRPORT_ID",
    "AIRPORT",
    "DISPLAY_AIRPORT_NAME",
    "DISPLAY_AIRPORT_CITY_NAME_FULL",
    "AIRPORT_WAC",
    "AIRPORT_COUNTRY_NAME",
    "AIRPORT_COUNTRY_CODE_ISO",
    "AIRPORT_STATE_NAME",
    "AIRPORT_STATE_CODE",
    "AIRPORT_STATE_FIPS",
    "CITY_MARKET_ID",
    "DISPLAY_CITY_MARKET_NAME_FULL",
    "LATITUDE",
    "LONGITUDE",
    "UTC_LOCAL_TIME_VARIATION",
    "AIRPORT_START_DATE",
    "AIRPORT_THRU_DATE",
    "AIRPORT_IS_CLOSED",
    "AIRPORT_IS_LATEST",
)


@dataclass(slots=True, kw_only=True, frozen=True)
class MasterDownloadDependencies:
    open_session: Callable[[], requests.Session]
    guard_capacity: Callable[[Path, int], None]
    form_url: str
    form_params: tuple[tuple[str, str], ...]
    fields: tuple[str, ...]


def default_form_params() -> dict[str, str]:
    return {"gnoyr_VQ": "FLL", "QO_fu146_anzr": ""}


def default_master_dependencies(
    guard_capacity: Callable[[Path, int], None],
) -> MasterDownloadDependencies:
    return MasterDownloadDependencies(
        open_session=requests.Session,
        guard_capacity=guard_capacity,
        form_url=BTS_FORM_URL,
        form_params=tuple(default_form_params().items()),
        fields=MASTER_FIELDS,
    )


def normalize_column_name(value: object) -> str:
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(value).strip())
    return re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_")


def hidden_fields(page: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for name in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION"):
        match = re.search(
            rf'(?:name|id)="{re.escape(name)}"[^>]*value="([^"]*)"',
            page,
            flags=re.IGNORECASE,
        )
        if match is None:
            raise RuntimeError(f"The BTS page did not contain {name}.")
        fields[name] = html.unescape(match.group(1))
    return fields


def valid_master_archive(
    path: Path, *, fields: tuple[str, ...] = MASTER_FIELDS
) -> bool:
    if not path.is_file() or path.stat().st_size == 0:
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            member = next(
                name
                for name in archive.namelist()
                if name.lower().endswith((".csv", ".txt"))
            )
            with archive.open(member) as stream:
                columns = {
                    normalize_column_name(column)
                    for column in pd.read_csv(stream, nrows=0).columns
                }
        return set(fields).issubset(columns)
    except (OSError, StopIteration, zipfile.BadZipFile, pd.errors.ParserError):
        return False


def download_raw_master_coordinate(
    destination: Path,
    *,
    dependencies: MasterDownloadDependencies,
    refresh: bool = False,
) -> str:
    if not refresh and valid_master_archive(destination, fields=dependencies.fields):
        return "reused"

    destination.parent.mkdir(parents=True, exist_ok=True)
    session = dependencies.open_session()
    session.headers.update(
        {"User-Agent": "EconResearch-AirportLocations/1.0 (BTS public data)"}
    )
    params = dict(dependencies.form_params)
    landing = session.get(dependencies.form_url, params=params, timeout=(30, 180))
    landing.raise_for_status()
    payload = hidden_fields(landing.text)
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
            **{field: "on" for field in dependencies.fields},
        }
    )
    response = session.post(
        dependencies.form_url,
        params=params,
        data=payload,
        headers={"Referer": landing.url},
        timeout=(30, 900),
    )
    response.raise_for_status()
    if not response.content.startswith(b"PK"):
        content_type = response.headers.get("Content-Type", "unknown")
        raise RuntimeError(f"BTS returned {content_type} instead of a ZIP archive.")

    temporary = destination.with_suffix(destination.suffix + ".part")
    dependencies.guard_capacity(destination, len(response.content))
    temporary.write_bytes(response.content)
    if not valid_master_archive(temporary, fields=dependencies.fields):
        temporary.unlink(missing_ok=True)
        raise RuntimeError("The downloaded BTS Master Coordinate archive is invalid.")
    temporary.replace(destination)
    return "downloaded"
