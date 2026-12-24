"""Quarterly market fares from DB1B Market tickets."""

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from ...ingestion.common.bts import canonical_airport_pair
from ..db1b import load_db1b
from .periods import db1b_periods_in_range, filter_quarters, quarters

_COLUMNS = (
    "year",
    "quarter",
    "origin",
    "dest",
    "mkt_fare",
    "passengers",
    "mkt_miles_flown",
)
_KEYS = ["market", "airport_1", "airport_2", "quarter"]


def load_db1b_aggregated(
    inputs: Sequence[str],
    start: str | None,
    end: str | None,
    fare_min: float,
    fare_max: float,
) -> tuple[pd.DataFrame, int]:
    """Return one row per market and quarter, and the number of DB1B rows in the quarter range.

    ``start`` and ``end`` are inclusive quarters; ``None`` leaves that side open. Rows outside
    the inclusive fare bounds, or with no passengers, are counted but not aggregated.
    """
    pieces: list[pd.DataFrame] = []
    row_count = 0
    for value in inputs:
        folder = Path(value).expanduser()
        for period in db1b_periods_in_range(folder, start, end):
            raw = load_db1b(folder, period, columns=_COLUMNS)
            standardized = filter_quarters(_standardize(raw), start, end)
            row_count += len(standardized)
            part = _aggregate(standardized, fare_min, fare_max)
            if part is not None:
                pieces.append(part)
    if not pieces:
        raise ValueError("No usable DB1B fare records found in the requested period.")
    return _combine(pieces), row_count


def _standardize(frame: pd.DataFrame) -> pd.DataFrame:
    airport_1, airport_2, market = canonical_airport_pair(frame["origin"], frame["dest"])
    result = pd.DataFrame(
        {
            "market": market,
            "airport_1": airport_1,
            "airport_2": airport_2,
            "quarter": quarters(frame),
            "fare": pd.to_numeric(frame["mkt_fare"], errors="coerce"),
            "fare_passengers": pd.to_numeric(frame["passengers"], errors="coerce").fillna(1),
            "db1b_distance": pd.to_numeric(frame["mkt_miles_flown"], errors="coerce"),
        }
    )
    return result.dropna(subset=["quarter", "airport_1", "airport_2", "fare"])


def _aggregate(standardized: pd.DataFrame, fare_min: float, fare_max: float) -> pd.DataFrame | None:
    clean = standardized[
        standardized["fare"].between(fare_min, fare_max, inclusive="both")
        & (standardized["fare_passengers"] > 0)
    ].copy()
    if clean.empty:
        return None
    clean["fare_weight"] = clean["fare"] * clean["fare_passengers"]
    has_distance = clean["db1b_distance"].notna()
    clean["distance_weight"] = clean["db1b_distance"] * clean["fare_passengers"]
    clean["distance_passengers"] = clean["fare_passengers"].where(has_distance, 0)
    return clean.groupby(_KEYS, observed=True, as_index=False).agg(
        fare_weight=("fare_weight", "sum"),
        sampled_passengers=("fare_passengers", "sum"),
        db1b_records=("fare", "size"),
        distance_weight=("distance_weight", "sum"),
        distance_passengers=("distance_passengers", "sum"),
    )


def _combine(pieces: list[pd.DataFrame]) -> pd.DataFrame:
    combined = pd.concat(pieces, ignore_index=True)
    final = combined.groupby(_KEYS, observed=True, as_index=False).agg(
        fare_weight=("fare_weight", "sum"),
        sampled_passengers=("sampled_passengers", "sum"),
        db1b_records=("db1b_records", "sum"),
        distance_weight=("distance_weight", "sum"),
        distance_passengers=("distance_passengers", "sum"),
    )
    final["average_fare"] = final["fare_weight"] / final["sampled_passengers"]
    final["log_average_fare"] = np.log(final["average_fare"])
    final["db1b_distance"] = np.where(
        final["distance_passengers"] > 0,
        final["distance_weight"] / final["distance_passengers"],
        np.nan,
    )
    return final.drop(columns=["fare_weight", "distance_weight", "distance_passengers"])
