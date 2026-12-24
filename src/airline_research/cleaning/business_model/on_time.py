"""Carrier-year punctuality from On-Time flights."""

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from ...ingestion.common.bts import clean_code
from ...ingestion.common.manifest import read_manifest
from ..on_time import load_ontime
from .common import carrier_filter, numeric, year_filter

ONTIME_COLUMNS = (
    "year",
    "month",
    "marketing_carrier",
    "operating_carrier",
    "dep_delay_new",
    "dep_del15",
    "arr_delay_new",
    "arr_del15",
    "cancelled",
    "diverted",
)


def _ontime_months_in_range(
    folder: Path, start_year: int | None, end_year: int | None
) -> list[str]:
    return [
        month
        for month in sorted(read_manifest(folder))
        if (start_year is None or int(month[:4]) >= start_year)
        and (end_year is None or int(month[:4]) <= end_year)
    ]


def _ontime_month_pieces(
    frame: pd.DataFrame,
    start_year: int | None,
    end_year: int | None,
    carriers: set[str] | None,
    carrier_column: str,
) -> list[pd.DataFrame]:
    frame, year = year_filter(frame, start_year=start_year, end_year=end_year)
    if frame.empty:
        return []
    carrier = clean_code(frame[carrier_column])
    cancelled = numeric(frame, ("cancelled",), 0).fillna(0)
    diverted = numeric(frame, ("diverted",), 0).fillna(0)
    dep_del15 = numeric(frame, ("dep_del15",))
    if dep_del15.isna().all():
        delay = numeric(frame, ("dep_delay_new",))
        dep_del15 = delay.ge(15).where(delay.notna())
    arr_del15 = numeric(frame, ("arr_del15",))
    if arr_del15.isna().all():
        delay = numeric(frame, ("arr_delay_new",))
        arr_del15 = delay.ge(15).where(delay.notna())
    clean = pd.DataFrame(
        {
            "carrier": carrier,
            "year": year,
            "month": numeric(frame, ("month",)),
            "dep_valid": (cancelled < 0.5) & dep_del15.notna(),
            "dep_on_time": (cancelled < 0.5) & dep_del15.lt(0.5),
            "arr_valid": (cancelled < 0.5) & (diverted < 0.5) & arr_del15.notna(),
            "arr_on_time": (cancelled < 0.5) & (diverted < 0.5) & arr_del15.lt(0.5),
        }
    )
    clean = carrier_filter(clean, carriers)
    if clean.empty:
        return []
    return [
        clean.groupby(["carrier", "year", "month"], observed=True, as_index=False).agg(
            dep_valid=("dep_valid", "sum"),
            dep_on_time=("dep_on_time", "sum"),
            arr_valid=("arr_valid", "sum"),
            arr_on_time=("arr_on_time", "sum"),
        )
    ]


def summarize_ontime_carrier_years(
    inputs: Sequence[str | Path] | None,
    *,
    start_year: int | None,
    end_year: int | None,
    carriers: set[str] | None,
    min_months: int,
    carrier_basis: str = "operating",
) -> tuple[pd.DataFrame, int]:
    if carrier_basis not in {"operating", "marketing"}:
        raise ValueError("on-time carrier basis must be 'operating' or 'marketing'")
    carrier_column = f"{carrier_basis}_carrier"
    pieces: list[pd.DataFrame] = []
    rows_read = 0
    for value in inputs or []:
        folder = Path(value).expanduser()
        for month in _ontime_months_in_range(folder, start_year, end_year):
            frame = load_ontime(folder, month, columns=ONTIME_COLUMNS)
            rows_read += len(frame)
            pieces.extend(
                _ontime_month_pieces(frame, start_year, end_year, carriers, carrier_column)
            )
    columns = [
        "carrier",
        "year",
        "departure_punctuality_pct",
        "arrival_punctuality_pct",
        "ontime_months",
    ]
    if not pieces:
        return pd.DataFrame(columns=pd.Index(columns)), rows_read
    monthly = (
        pd.concat(pieces, ignore_index=True)
        .groupby(["carrier", "year", "month"], observed=True, as_index=False)
        .sum(numeric_only=True)
    )
    annual = monthly.groupby(["carrier", "year"], observed=True, as_index=False).agg(
        dep_valid=("dep_valid", "sum"),
        dep_on_time=("dep_on_time", "sum"),
        arr_valid=("arr_valid", "sum"),
        arr_on_time=("arr_on_time", "sum"),
        ontime_months=("month", "nunique"),
    )
    annual["departure_punctuality_pct"] = annual["dep_on_time"] / annual["dep_valid"] * 100
    annual["arrival_punctuality_pct"] = annual["arr_on_time"] / annual["arr_valid"] * 100
    incomplete = annual["ontime_months"] < min_months
    annual.loc[incomplete, ["departure_punctuality_pct", "arrival_punctuality_pct"]] = np.nan
    return annual[columns], rows_read
