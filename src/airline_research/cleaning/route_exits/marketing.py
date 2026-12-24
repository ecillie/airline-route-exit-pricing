"""Marketing-carrier monthly routes from On-Time flights, and the known carrier names."""

from pathlib import Path
from types import MappingProxyType

import numpy as np
import pandas as pd

from ...ingestion.common.bts import canonical_airport_pair, clean_code
from ...ingestion.common.manifest import read_manifest
from ..on_time import load_ontime

KNOWN_CARRIER_NAMES = MappingProxyType(
    {
        "9E": "Endeavor Air",
        "AA": "American Airlines",
        "AS": "Alaska Airlines",
        "B6": "JetBlue Airways",
        "C5": "CommuteAir",
        "DL": "Delta Air Lines",
        "F9": "Frontier Airlines",
        "G4": "Allegiant Air",
        "G7": "GoJet Airlines",
        "HA": "Hawaiian Airlines",
        "MQ": "Envoy Air",
        "MX": "Breeze Airways",
        "NK": "Spirit Airlines",
        "OH": "PSA Airlines",
        "OO": "SkyWest Airlines",
        "PT": "Piedmont Airlines",
        "QX": "Horizon Air",
        "UA": "United Airlines",
        "WN": "Southwest Airlines",
        "YV": "Mesa Airlines",
        "YX": "Republic Airways",
        "ZW": "Air Wisconsin",
    }
)

_COLUMNS = (
    "year",
    "month",
    "marketing_carrier",
    "operating_carrier",
    "origin",
    "dest",
    "cancelled",
)
_DETAIL_KEYS = ["route", "airport_1", "airport_2", "carrier", "operator", "month"]
_KEYS = ["route", "airport_1", "airport_2", "carrier", "month"]


def load_marketing_carrier_monthly_routes(
    folder: str | Path,
    *,
    start: pd.Period | None,
    end: pd.Period | None,
    directional: bool,
    min_active_departures: float,
) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    """Return monthly routes, their operator detail, and the number of On-Time rows read.

    The routes hold one row per route, marketing carrier and month; the detail splits each by
    operator. ``start`` and ``end`` are inclusive months; ``None`` leaves that side open.
    """
    folder = Path(folder).expanduser()
    pieces: list[pd.DataFrame] = []
    rows_read = 0
    for month in _months_in_range(folder, start, end):
        raw = load_ontime(folder, month, columns=_COLUMNS)
        rows_read += len(raw)
        clean = _standardize(raw, directional=directional, start=start, end=end)
        if not clean.empty:
            pieces.append(_aggregate(clean))
    if not pieces:
        raise ValueError("No usable marketing-carrier records were found.")
    operator_detail = _aggregate(pd.concat(pieces, ignore_index=True))
    monthly = operator_detail.groupby(_KEYS, observed=True, as_index=False).agg(
        departures=("performed_flights", "sum"),
        scheduled_flights=("flights", "sum"),
    )
    monthly["carrier_name"] = monthly["carrier"].map(KNOWN_CARRIER_NAMES)
    monthly["city_1"] = pd.NA
    monthly["city_2"] = pd.NA
    monthly["seats"] = np.nan
    monthly["passengers"] = np.nan
    monthly["active"] = monthly["departures"] >= min_active_departures
    return monthly.sort_values(_KEYS), operator_detail, rows_read


def _months_in_range(folder: Path, start: pd.Period | None, end: pd.Period | None) -> list[str]:
    """Return the recorded on-time months of ``folder`` inside the month range, oldest first."""
    first = str(start) if start is not None else ""
    last = str(end) if end is not None else "9999-99"
    selected = [month for month in sorted(read_manifest(folder)) if first <= month <= last]
    if not selected:
        raise FileNotFoundError(f"No on-time months in {folder} overlap the requested period.")
    return selected


def _standardize(
    frame: pd.DataFrame,
    *,
    directional: bool,
    start: pd.Period | None,
    end: pd.Period | None,
) -> pd.DataFrame:
    year = pd.to_numeric(frame["year"], errors="coerce").astype("Int64")
    month_number = pd.to_numeric(frame["month"], errors="coerce").astype("Int64")
    period = pd.Series(
        pd.PeriodIndex(year.astype(str) + "-" + month_number.astype(str), freq="M"),
        index=frame.index,
    )
    keep = pd.Series(True, index=frame.index)
    if start is not None:
        keep &= period >= start
    if end is not None:
        keep &= period <= end
    frame = frame.loc[keep]
    period = period.loc[keep]
    airport_1, airport_2, route = canonical_airport_pair(
        frame["origin"], frame["dest"], directional=directional
    )
    cancelled = pd.to_numeric(frame["cancelled"], errors="coerce").fillna(0)
    result = pd.DataFrame(
        {
            "route": route,
            "airport_1": airport_1,
            "airport_2": airport_2,
            "carrier": clean_code(frame["marketing_carrier"]),
            "operator": clean_code(frame["operating_carrier"]),
            "month": period,
            "flights": 1,
            "performed_flights": (cancelled < 0.5).astype(int),
        }
    )
    return result[
        result["airport_1"].notna()
        & result["airport_2"].notna()
        & (result["airport_1"] != result["airport_2"])
        & result["carrier"].notna()
        & result["operator"].notna()
    ]


def _aggregate(rows: pd.DataFrame) -> pd.DataFrame:
    return rows.groupby(_DETAIL_KEYS, observed=True, as_index=False).agg(
        flights=("flights", "sum"),
        performed_flights=("performed_flights", "sum"),
    )
