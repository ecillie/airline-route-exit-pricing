"""Acquire and validate unmanaged DB1B and BTS Form archives."""

import csv
import io
import zipfile
from pathlib import Path
from typing import Protocol, runtime_checkable

import requests

from ..bts import (
    normalize_column_name,
    stream_response_to_zip,
    valid_zip,
    webform_state,
)

BTS_FORM_URL = "https://www.transtats.bts.gov/DL_SelectFields.aspx"
DB1B_URL = (
    "https://transtats.bts.gov/PREZIP/"
    "Origin_and_Destination_Survey_DB1BMarket_{year}_{quarter}.zip"
)


def download_raw_db1b_quarter(
    session: requests.Session,
    destination: Path,
    *,
    year: int,
    quarter: int,
    force: bool = False,
) -> str:
    if not force and valid_zip(destination):
        return "reused"
    destination.parent.mkdir(parents=True, exist_ok=True)
    response = session.get(
        DB1B_URL.format(year=year, quarter=quarter),
        stream=True,
        timeout=(30, 1800),
    )
    stream_response_to_zip(response, destination)
    return "downloaded"


@runtime_checkable
class FormArchiveSpec(Protocol):
    @property
    def key(self) -> str: ...

    @property
    def form_code(self) -> str: ...

    @property
    def table_parameter(self) -> str: ...

    @property
    def fields(self) -> tuple[str, ...]: ...

    @property
    def required_aliases(self) -> tuple[tuple[str, ...], ...]: ...


def archive_columns(path: Path) -> set[str]:
    if not valid_zip(path):
        return set()
    with zipfile.ZipFile(path) as archive:
        members = [
            member
            for member in archive.namelist()
            if member.lower().endswith((".csv", ".txt"))
            and not member.startswith("__MACOSX/")
        ]
        if not members:
            return set()
        with archive.open(members[0]) as binary:
            text = io.TextIOWrapper(binary, encoding="utf-8-sig", errors="replace")
            header = next(csv.reader(text), [])
    return {normalize_column_name(column) for column in header}


def archive_has_required_columns(path: Path, spec: FormArchiveSpec) -> bool:
    columns = archive_columns(path)
    return bool(columns) and all(
        any(normalize_column_name(alias) in columns for alias in aliases)
        for aliases in spec.required_aliases
    )


def form_payload(spec: FormArchiveSpec, *, year: int, period: str) -> dict[str, str]:
    return {
        "__EVENTTARGET": "",
        "__EVENTARGUMENT": "",
        "__LASTFOCUS": "",
        "txtSearch": "",
        "btnDownload": "Download",
        "cboGeography": "All",
        "cboYear": str(year),
        "cboPeriod": period,
        **{field: "on" for field in spec.fields},
    }


def download_raw_form_archive(
    session: requests.Session,
    spec: FormArchiveSpec,
    destination: Path,
    *,
    year: int,
    month: int | None = None,
    force: bool = False,
) -> str:
    if not force and archive_has_required_columns(destination, spec):
        return "reused"
    destination.parent.mkdir(parents=True, exist_ok=True)
    params = {"QO_fu146_anzr": spec.table_parameter, "gnoyr_VQ": spec.form_code}
    landing = session.get(BTS_FORM_URL, params=params, timeout=(30, 180))
    landing.raise_for_status()
    payload = webform_state(landing.text, form_name=f"BTS {spec.key} form")
    payload.update(form_payload(spec, year=year, period=str(month) if month else "All"))
    response = session.post(
        BTS_FORM_URL,
        params=params,
        data=payload,
        headers={"Referer": landing.url},
        stream=True,
        timeout=(30, 1800),
    )
    stream_response_to_zip(response, destination)
    if not archive_has_required_columns(destination, spec):
        raise RuntimeError(
            f"Downloaded {destination.name}, but it lacks columns required for {spec.key}."
        )
    return "downloaded"
