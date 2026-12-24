"""Quarterly market and carrier operations from T-100 segments."""

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from ...ingestion.common.bts import canonical_airport_pair, clean_code
from ..t100 import load_t100
from .periods import filter_quarters, quarters, t100_years_in_range

_COLUMNS = (
    "year",
    "quarter",
    "origin",
    "dest",
    "carrier",
    "departures_performed",
    "seats",
    "passengers",
    "distance",
)
_KEYS = ["market", "airport_1", "airport_2", "carrier", "quarter"]


def load_t100_aggregated(
    inputs: Sequence[str],
    start: str | None,
    end: str | None,
) -> tuple[pd.DataFrame, int]:
    """Return one row per market, carrier and quarter, and the number of T-100 rows kept.

    ``start`` and ``end`` are inclusive quarters; ``None`` leaves that side open.
    """
    pieces: list[pd.DataFrame] = []
    row_count = 0
    for value in inputs:
        folder = Path(value).expanduser()
        for year in t100_years_in_range(folder, start, end):
            raw = load_t100(folder, year, columns=_COLUMNS)
            clean = filter_quarters(_standardize(raw), start, end)
            row_count += len(clean)
            if not clean.empty:
                pieces.append(_aggregate(clean))
    if not pieces:
        raise ValueError("No usable T-100 records found in the requested period.")
    return _combine(pieces), row_count


def _standardize(frame: pd.DataFrame) -> pd.DataFrame:
    airport_1, airport_2, market = canonical_airport_pair(frame["origin"], frame["dest"])
    result = pd.DataFrame(
        {
            "market": market,
            "airport_1": airport_1,
            "airport_2": airport_2,
            "quarter": quarters(frame),
            "carrier": clean_code(frame["carrier"]),
            "departures": pd.to_numeric(frame["departures_performed"], errors="coerce").fillna(0),
            "seats": pd.to_numeric(frame["seats"], errors="coerce").fillna(0),
            "passengers": pd.to_numeric(frame["passengers"], errors="coerce").fillna(0),
            "distance": pd.to_numeric(frame["distance"], errors="coerce"),
            # T-100 segments carry no delay or cancellation columns.
            "arr_delay": np.nan,
            "cancelled": np.nan,
        }
    )
    return result.dropna(subset=["quarter", "airport_1", "airport_2", "carrier"])


def _aggregate(rows: pd.DataFrame) -> pd.DataFrame:
    grouped = (
        rows.groupby(_KEYS, observed=True, as_index=False)
        .agg(
            departures=("departures", "sum"),
            seats=("seats", "sum"),
            passengers=("passengers", "sum"),
            distance=("distance", "mean"),
            arr_delay_total=("arr_delay", "sum"),
            cancellations=("cancelled", "sum"),
        )
        .sort_values(_KEYS)
    )
    grouped["active"] = (
        (grouped["departures"] > 0) | (grouped["seats"] > 0) | (grouped["passengers"] > 0)
    )
    return grouped


def _combine(pieces: list[pd.DataFrame]) -> pd.DataFrame:
    combined = pd.concat(pieces, ignore_index=True)
    final = (
        combined.groupby(_KEYS, observed=True, as_index=False)
        .agg(
            departures=("departures", "sum"),
            seats=("seats", "sum"),
            passengers=("passengers", "sum"),
            distance=("distance", "mean"),
            arr_delay_total=("arr_delay_total", "sum"),
            cancellations=("cancellations", "sum"),
        )
        .sort_values(_KEYS)
    )
    final["active"] = (final["departures"] > 0) | (final["seats"] > 0) | (final["passengers"] > 0)
    return final
