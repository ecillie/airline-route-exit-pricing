"""Shared helpers for BTS column names, airport codes, and form downloads."""

import html
import re
import zipfile
from pathlib import Path

import pandas as pd

SUPPORTED_SUFFIXES = (".csv", ".csv.gz", ".zip", ".parquet")

WEBFORM_STATE_FIELDS = (
    "__VIEWSTATE",
    "__VIEWSTATEGENERATOR",
    "__EVENTVALIDATION",
)


def normalize_column_name(column: object) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", str(column).strip().upper()).strip("_")


def normalize_columns(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result.columns = [normalize_column_name(column) for column in result.columns]
    return result


def clean_code(values: pd.Series) -> pd.Series:
    return values.astype("string").str.strip().str.upper()


def canonical_airport_pair(
    origin: pd.Series, destination: pd.Series, *, directional: bool = False
) -> tuple[pd.Series, pd.Series, pd.Series]:
    origin = clean_code(origin)
    destination = clean_code(destination)
    if directional:
        return origin, destination, origin + "->" + destination
    forward = origin <= destination
    airport_1 = origin.where(forward, destination)
    airport_2 = destination.where(forward, origin)
    return airport_1, airport_2, airport_1 + "-" + airport_2


def valid_zip(path: Path) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            return bool(archive.namelist()) and archive.testzip() is None
    except zipfile.BadZipFile:
        return False


def webform_state(page: str, *, form_name: str = "BTS form") -> dict[str, str]:
    fields: dict[str, str] = {}
    for name in WEBFORM_STATE_FIELDS:
        patterns = (
            rf'name="{re.escape(name)}"[^>]*value="([^"]*)"',
            rf'id="{re.escape(name)}"[^>]*value="([^"]*)"',
        )
        match = next(
            (
                found
                for pattern in patterns
                if (found := re.search(pattern, page, flags=re.IGNORECASE))
            ),
            None,
        )
        if match is None:
            raise RuntimeError(f"Could not find {name} on the {form_name}.")
        fields[name] = html.unescape(match.group(1))
    return fields
