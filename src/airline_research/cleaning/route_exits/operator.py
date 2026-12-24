"""Operator-carrier monthly routes from T-100 segments."""

from collections.abc import Iterable
from pathlib import Path

import pandas as pd

from ...ingestion.common.bts import canonical_airport_pair, clean_code
from ...ingestion.common.manifest import read_manifest
from ..t100 import load_t100

_COLUMNS = (
    "year",
    "month",
    "origin",
    "dest",
    "carrier",
    "carrier_name",
    "origin_city_name",
    "dest_city_name",
    "class",
    "departures_performed",
    "seats",
    "passengers",
)
_KEYS = ["route", "airport_1", "airport_2", "carrier", "month"]


def load_operator_monthly_routes(
    folders: Iterable[str | Path],
    *,
    start: pd.Period | None,
    end: pd.Period | None,
    service_classes: Iterable[str] | None,
    directional: bool,
    min_active_departures: float,
) -> tuple[pd.DataFrame, int]:
    """Return one row per route, carrier and month, and the number of T-100 rows read.

    ``start`` and ``end`` are inclusive months; ``None`` leaves that side open.
    ``service_classes`` of ``None`` keeps every class.
    """
    classes = (
        None
        if service_classes is None
        else frozenset(value.strip().upper() for value in service_classes)
    )
    pieces: list[pd.DataFrame] = []
    rows_read = 0
    for value in folders:
        folder = Path(value).expanduser()
        for year in _years_in_range(folder, start, end):
            raw = load_t100(folder, year, columns=_COLUMNS)
            rows_read += len(raw)
            clean = _standardize(
                raw, directional=directional, service_classes=classes, start=start, end=end
            )
            if not clean.empty:
                pieces.append(_aggregate(clean))
    if not pieces:
        raise ValueError("No qualifying T-100 records were found.")
    monthly = _aggregate(pd.concat(pieces, ignore_index=True))
    monthly["active"] = (monthly["departures"] >= min_active_departures) & (monthly["seats"] > 0)
    return monthly.sort_values(_KEYS), rows_read


def _years_in_range(folder: Path, start: pd.Period | None, end: pd.Period | None) -> list[str]:
    """Return the recorded T-100 years of ``folder`` overlapping the month range."""
    first = str(start.year) if start is not None else ""
    last = str(end.year) if end is not None else "9999"
    selected = [year for year in sorted(read_manifest(folder)) if first <= year <= last]
    if not selected:
        raise FileNotFoundError(f"No T-100 years in {folder} overlap the requested period.")
    return selected


def _standardize(
    frame: pd.DataFrame,
    *,
    directional: bool,
    service_classes: frozenset[str] | None,
    start: pd.Period | None,
    end: pd.Period | None,
) -> pd.DataFrame:
    if service_classes is not None:
        frame = frame[clean_code(frame["class"]).isin(service_classes)].copy()
    year = pd.to_numeric(frame["year"], errors="coerce").astype("Int64")
    month_number = pd.to_numeric(frame["month"], errors="coerce").astype("Int64")
    frame["month"] = pd.PeriodIndex(year.astype(str) + "-" + month_number.astype(str), freq="M")
    if start is not None:
        frame = frame[frame["month"] >= start]
    if end is not None:
        frame = frame[frame["month"] <= end]

    origin = clean_code(frame["origin"])
    destination = clean_code(frame["dest"])
    airport_1, airport_2, route = canonical_airport_pair(
        origin, destination, directional=directional
    )
    origin_city = frame["origin_city_name"].astype("string").str.strip()
    destination_city = frame["dest_city_name"].astype("string").str.strip()
    if directional:
        city_1, city_2 = origin_city, destination_city
    else:
        forward = origin <= destination
        city_1 = origin_city.where(forward, destination_city)
        city_2 = destination_city.where(forward, origin_city)

    result = pd.DataFrame(
        {
            "route": route,
            "airport_1": airport_1,
            "airport_2": airport_2,
            "city_1": city_1,
            "city_2": city_2,
            "carrier": clean_code(frame["carrier"]),
            "carrier_name": frame["carrier_name"].astype("string").str.strip(),
            "month": frame["month"],
            "departures": pd.to_numeric(frame["departures_performed"], errors="coerce").fillna(0),
            "seats": pd.to_numeric(frame["seats"], errors="coerce").fillna(0),
            "passengers": pd.to_numeric(frame["passengers"], errors="coerce").fillna(0),
        }
    )
    return result[
        result["airport_1"].notna()
        & result["airport_2"].notna()
        & (result["airport_1"] != result["airport_2"])
        & result["carrier"].notna()
    ]


def _aggregate(rows: pd.DataFrame) -> pd.DataFrame:
    return rows.groupby(_KEYS, observed=True, as_index=False).agg(
        city_1=("city_1", "first"),
        city_2=("city_2", "first"),
        carrier_name=("carrier_name", "first"),
        departures=("departures", "sum"),
        seats=("seats", "sum"),
        passengers=("passengers", "sum"),
    )
