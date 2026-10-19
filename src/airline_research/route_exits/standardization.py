"""Normalize monthly T-100 and marketing-carrier source chunks."""

from collections.abc import Iterable

import pandas as pd

from ..bts import canonical_airport_pair, clean_code, normalize_columns
from .config import (
    MARKETING_ALIASES,
    MARKETING_COLUMNS,
    OPTIONAL_COLUMNS,
    REQUIRED_COLUMNS,
)


def selected_columns(all_columns: Iterable[object]) -> list[str]:
    normalized = {str(column).strip().upper() for column in all_columns}
    missing = REQUIRED_COLUMNS - normalized
    if len(missing) > 0:
        raise ValueError(f"T-100 file is missing required columns: {sorted(missing)}")
    return sorted((REQUIRED_COLUMNS | OPTIONAL_COLUMNS) & normalized)


def resolve_marketing_columns(frame: pd.DataFrame) -> pd.DataFrame:
    frame = normalize_columns(frame)
    resolved: dict[str, str] = {}
    for logical, aliases in MARKETING_ALIASES.items():
        if actual := next((alias for alias in aliases if alias in frame.columns), None):
            resolved[logical] = actual
    missing = MARKETING_COLUMNS - set(resolved)
    if len(missing) > 0:
        raise ValueError(
            f"Marketing-carrier file is missing columns: {sorted(missing)}"
        )
    return frame[list(resolved.values())].rename(
        columns={actual: logical for logical, actual in resolved.items()}
    )


def standardize_t100_chunk(
    frame: pd.DataFrame,
    *,
    directional: bool,
    service_classes: set[str] | None,
    start_month: pd.Period | None,
    end_month: pd.Period | None,
) -> pd.DataFrame:
    frame = normalize_columns(frame)
    if service_classes is not None and "CLASS" in frame.columns:
        frame = frame[clean_code(frame["CLASS"]).isin(service_classes)].copy()
    year = pd.to_numeric(frame["YEAR"], errors="coerce").astype("Int64")
    month_number = pd.to_numeric(frame["MONTH"], errors="coerce").astype("Int64")
    frame["month"] = pd.PeriodIndex(
        year.astype(str) + "-" + month_number.astype(str), freq="M"
    )
    if start_month is not None:
        frame = frame[frame["month"] >= start_month]
    if end_month is not None:
        frame = frame[frame["month"] <= end_month]

    origin = clean_code(frame["ORIGIN"])
    destination = clean_code(frame["DEST"])
    airport_1, airport_2, route = canonical_airport_pair(
        origin, destination, directional=directional
    )
    origin_city = (
        frame["ORIGIN_CITY_NAME"].astype("string").str.strip()
        if "ORIGIN_CITY_NAME" in frame.columns
        else pd.Series(pd.NA, index=frame.index, dtype="string")
    )
    destination_city = (
        frame["DEST_CITY_NAME"].astype("string").str.strip()
        if "DEST_CITY_NAME" in frame.columns
        else pd.Series(pd.NA, index=frame.index, dtype="string")
    )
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
            "carrier": clean_code(frame["UNIQUE_CARRIER"]),
            "carrier_name": (
                frame["UNIQUE_CARRIER_NAME"].astype("string").str.strip()
                if "UNIQUE_CARRIER_NAME" in frame.columns
                else pd.Series(pd.NA, index=frame.index, dtype="string")
            ),
            "month": frame["month"],
            "departures": pd.to_numeric(
                frame["DEPARTURES_PERFORMED"], errors="coerce"
            ).fillna(0),
            "seats": pd.to_numeric(frame["SEATS"], errors="coerce").fillna(0),
            "passengers": pd.to_numeric(frame["PASSENGERS"], errors="coerce").fillna(0),
        }
    )
    return result[
        result["airport_1"].notna()
        & result["airport_2"].notna()
        & (result["airport_1"] != result["airport_2"])
        & result["carrier"].notna()
    ]


def standardize_marketing_chunk(
    raw: pd.DataFrame,
    *,
    directional: bool,
    start: pd.Period | None,
    end: pd.Period | None,
) -> pd.DataFrame:
    year = pd.to_numeric(raw["YEAR"], errors="coerce").astype("Int64")
    month_number = pd.to_numeric(raw["MONTH"], errors="coerce").astype("Int64")
    period = pd.Series(
        pd.PeriodIndex(year.astype(str) + "-" + month_number.astype(str), freq="M"),
        index=raw.index,
    )
    keep = pd.Series(True, index=raw.index)
    if start is not None:
        keep &= period >= start
    if end is not None:
        keep &= period <= end
    raw = raw.loc[keep]
    period = period.loc[keep]
    airport_1, airport_2, route = canonical_airport_pair(
        raw["ORIGIN"], raw["DEST"], directional=directional
    )
    cancelled = pd.to_numeric(raw["CANCELLED"], errors="coerce").fillna(0)
    clean = pd.DataFrame(
        {
            "route": route,
            "airport_1": airport_1,
            "airport_2": airport_2,
            "carrier": clean_code(raw["MARKETING_AIRLINE_NETWORK"]),
            "operator": clean_code(raw["OPERATING_AIRLINE"]),
            "month": period,
            "flights": 1,
            "performed_flights": (cancelled < 0.5).astype(int),
        }
    )
    return clean[
        clean["airport_1"].notna()
        & clean["airport_2"].notna()
        & (clean["airport_1"] != clean["airport_2"])
        & clean["carrier"].notna()
        & clean["operator"].notna()
    ]
