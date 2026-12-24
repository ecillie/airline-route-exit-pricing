"""Normalize monthly marketing-carrier source chunks."""

import pandas as pd

from ..ingestion.common.bts import canonical_airport_pair, clean_code, normalize_columns
from .config import MARKETING_ALIASES, MARKETING_COLUMNS


def resolve_marketing_columns(frame: pd.DataFrame) -> pd.DataFrame:
    frame = normalize_columns(frame)
    resolved: dict[str, str] = {}
    for logical, aliases in MARKETING_ALIASES.items():
        if actual := next((alias for alias in aliases if alias in frame.columns), None):
            resolved[logical] = actual
    missing = MARKETING_COLUMNS - set(resolved)
    if len(missing) > 0:
        raise ValueError(f"Marketing-carrier file is missing columns: {sorted(missing)}")
    return frame[list(resolved.values())].rename(
        columns={actual: logical for logical, actual in resolved.items()}
    )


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
