"""Carrier-year average domestic fares from DB1B."""

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from ...ingestion.common.bts import clean_code
from ...ingestion.common.manifest import read_manifest
from ..db1b import load_db1b
from .common import carrier_filter, numeric, year_filter

DB1B_COLUMNS = (
    "year",
    "quarter",
    "origin_country",
    "dest_country",
    "carrier",
    "passengers",
    "mkt_fare",
)


def _db1b_period_pieces(
    frame: pd.DataFrame, start_year: int | None, end_year: int | None, carriers: set[str] | None
) -> list[pd.DataFrame]:
    frame, year = year_filter(frame, start_year=start_year, end_year=end_year)
    if frame.empty:
        return []
    domestic = clean_code(frame["origin_country"]).isin({"US", "USA"}) & clean_code(
        frame["dest_country"]
    ).isin({"US", "USA"})
    frame = frame.loc[domestic]
    year = year.loc[frame.index]
    passenger = numeric(frame, ("passengers",)).fillna(1)
    clean = pd.DataFrame(
        {
            "carrier": clean_code(frame["carrier"]),
            "year": year,
            "quarter": numeric(frame, ("quarter",)),
            "fare_weight": passenger,
            "weighted_fare": numeric(frame, ("mkt_fare",)) * passenger,
        }
    )
    clean = carrier_filter(clean, carriers)
    clean = clean[
        clean["carrier"].notna() & clean["fare_weight"].gt(0) & clean["weighted_fare"].notna()
    ]
    if clean.empty:
        return []
    return [
        clean.groupby(["carrier", "year", "quarter"], observed=True, as_index=False).agg(
            fare_weight=("fare_weight", "sum"),
            weighted_fare=("weighted_fare", "sum"),
        )
    ]


def _db1b_periods_in_years(folder: Path, start_year: int | None, end_year: int | None) -> list[str]:
    return [
        period
        for period in sorted(read_manifest(folder))
        if (start_year is None or int(period[:4]) >= start_year)
        and (end_year is None or int(period[:4]) <= end_year)
    ]


def summarize_db1b_carrier_years(
    inputs: Sequence[str | Path] | None,
    *,
    start_year: int | None,
    end_year: int | None,
    carriers: set[str] | None,
    min_quarters: int,
) -> tuple[pd.DataFrame, int]:
    pieces: list[pd.DataFrame] = []
    rows_read = 0
    for value in inputs or ():
        folder = Path(value).expanduser()
        for period in _db1b_periods_in_years(folder, start_year, end_year):
            frame = load_db1b(folder, period, columns=DB1B_COLUMNS)
            rows_read += len(frame)
            pieces.extend(_db1b_period_pieces(frame, start_year, end_year, carriers))
    columns = ["carrier", "year", "db1b_average_fare_usd", "db1b_quarters"]
    if not pieces:
        return pd.DataFrame(columns=pd.Index(columns)), rows_read
    quarterly = (
        pd.concat(pieces, ignore_index=True)
        .groupby(["carrier", "year", "quarter"], observed=True, as_index=False)
        .agg(fare_weight=("fare_weight", "sum"), weighted_fare=("weighted_fare", "sum"))
    )
    annual = quarterly.groupby(["carrier", "year"], observed=True, as_index=False).agg(
        fare_weight=("fare_weight", "sum"),
        weighted_fare=("weighted_fare", "sum"),
        db1b_quarters=("quarter", "nunique"),
    )
    annual["db1b_average_fare_usd"] = annual["weighted_fare"] / annual["fare_weight"]
    annual.loc[annual["db1b_quarters"] < min_quarters, "db1b_average_fare_usd"] = np.nan
    return annual[columns], rows_read
