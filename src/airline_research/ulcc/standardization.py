"""Normalize T-100 and DB1B source columns for quarterly ULCC analysis."""

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pandas as pd

from ..bts import canonical_airport_pair, normalize_columns
from .source_selection import quarter_from_filename


@dataclass(slots=True, kw_only=True, frozen=True)
class ColumnCatalog:
    aliases: MappingProxyType[str, tuple[str, ...]]
    t100_logical_columns: frozenset[str]
    db1b_logical_columns: frozenset[str]

    def wanted_columns(
        self, logical_columns: frozenset[str] | set[str]
    ) -> frozenset[str]:
        return frozenset(
            alias
            for logical_name in logical_columns
            for alias in self.aliases[logical_name]
        )

    @property
    def t100_columns(self) -> frozenset[str]:
        return self.wanted_columns(self.t100_logical_columns)

    @property
    def db1b_columns(self) -> frozenset[str]:
        return self.wanted_columns(self.db1b_logical_columns)


def column_catalog() -> ColumnCatalog:
    return ColumnCatalog(
        aliases=MappingProxyType(
            {
                "year": ("YEAR",),
                "quarter": ("QUARTER",),
                "origin": ("ORIGIN", "ORIGIN_AIRPORT"),
                "destination": ("DEST", "DESTINATION", "DEST_AIRPORT"),
                "carrier": (
                    "OP_UNIQUE_CARRIER",
                    "UNIQUE_CARRIER",
                    "REPORTING_CARRIER",
                    "TK_CARRIER",
                    "TKCARRIER",
                    "RPCARRIER",
                    "OPCARRIER",
                    "CARRIER",
                ),
                "departures": (
                    "DEPARTURES_PERFORMED",
                    "DEPARTURES_SCHEDULED",
                    "DEPARTURES",
                ),
                "seats": ("SEATS",),
                "t100_passengers": ("PASSENGERS",),
                "fare": ("MARKET_FARE", "MKT_FARE", "MKTFARE", "ITIN_FARE", "FARE"),
                "db1b_passengers": ("PASSENGERS",),
                "distance": (
                    "MARKET_MILES_FLOWN",
                    "MKT_MILES_FLW",
                    "MKTMILESFLOWN",
                    "MKT_DISTANCE",
                    "MKTDISTANCE",
                    "DISTANCE",
                    "NONSTOP_MILES",
                    "NONSTOPMILES",
                ),
                "arr_delay": ("ARR_DELAY", "ARRIVAL_DELAY"),
                "cancelled": ("CANCELLED", "CANCELLATIONS"),
            }
        ),
        t100_logical_columns=frozenset(
            {
                "year",
                "quarter",
                "origin",
                "destination",
                "carrier",
                "departures",
                "seats",
                "t100_passengers",
                "distance",
                "arr_delay",
                "cancelled",
            }
        ),
        db1b_logical_columns=frozenset(
            {
                "year",
                "quarter",
                "origin",
                "destination",
                "carrier",
                "fare",
                "db1b_passengers",
                "distance",
            }
        ),
    )


def choose_column(
    frame: pd.DataFrame,
    logical_name: str,
    *,
    required: bool,
    catalog: ColumnCatalog,
) -> str | None:
    column = next(
        (alias for alias in catalog.aliases[logical_name] if alias in frame.columns),
        None,
    )
    if required and column is None:
        raise ValueError(
            f"Missing {logical_name!r}; expected one of {catalog.aliases[logical_name]}. "
            f"Available columns include: {list(frame.columns[:30])}"
        )
    return column


def make_quarter(
    frame: pd.DataFrame, source: Path, catalog: ColumnCatalog
) -> pd.Series:
    year_col = choose_column(frame, "year", required=False, catalog=catalog)
    quarter_col = choose_column(frame, "quarter", required=False, catalog=catalog)
    if year_col and quarter_col:
        year = pd.to_numeric(frame[year_col], errors="coerce").astype("Int64")
        quarter = pd.to_numeric(frame[quarter_col], errors="coerce").astype("Int64")
        return pd.Series(
            pd.PeriodIndex(year.astype(str) + "Q" + quarter.astype(str), freq="Q"),
            index=frame.index,
        )
    inferred = quarter_from_filename(source)
    if inferred is None:
        raise ValueError(
            f"{source}: need YEAR and QUARTER columns or a YYYYQ# filename token."
        )
    return pd.Series(inferred, index=frame.index, dtype="period[Q-DEC]")


def canonical_market(origin: pd.Series, destination: pd.Series) -> pd.DataFrame:
    airport_1, airport_2, market = canonical_airport_pair(origin, destination)
    return pd.DataFrame(
        {"airport_1": airport_1, "airport_2": airport_2, "market": market}
    )


def numeric(
    frame: pd.DataFrame,
    logical_name: str,
    default: float,
    catalog: ColumnCatalog,
) -> pd.Series:
    column = choose_column(frame, logical_name, required=False, catalog=catalog)
    if column is None:
        return pd.Series(default, index=frame.index, dtype=float)
    return pd.to_numeric(frame[column], errors="coerce").fillna(default)


def standardize_t100(
    frame: pd.DataFrame, source: Path, catalog: ColumnCatalog
) -> pd.DataFrame:
    frame = normalize_columns(frame)
    origin = choose_column(frame, "origin", required=True, catalog=catalog)
    destination = choose_column(frame, "destination", required=True, catalog=catalog)
    carrier = choose_column(frame, "carrier", required=True, catalog=catalog)
    market = canonical_market(frame[origin], frame[destination])
    result = market.assign(
        quarter=make_quarter(frame, source, catalog),
        carrier=frame[carrier].astype("string").str.strip().str.upper(),
        departures=numeric(frame, "departures", 0, catalog),
        seats=numeric(frame, "seats", 0, catalog),
        passengers=numeric(frame, "t100_passengers", 0, catalog),
        distance=numeric(frame, "distance", np.nan, catalog),
        arr_delay=numeric(frame, "arr_delay", np.nan, catalog),
        cancelled=numeric(frame, "cancelled", np.nan, catalog),
    )
    return result.dropna(subset=["quarter", "airport_1", "airport_2", "carrier"])


def standardize_db1b(
    frame: pd.DataFrame, source: Path, catalog: ColumnCatalog
) -> pd.DataFrame:
    frame = normalize_columns(frame)
    origin = choose_column(frame, "origin", required=True, catalog=catalog)
    destination = choose_column(frame, "destination", required=True, catalog=catalog)
    carrier = choose_column(frame, "carrier", required=False, catalog=catalog)
    fare = choose_column(frame, "fare", required=True, catalog=catalog)
    passengers = choose_column(
        frame, "db1b_passengers", required=False, catalog=catalog
    )
    market = canonical_market(frame[origin], frame[destination])
    result = market.assign(
        quarter=make_quarter(frame, source, catalog),
        ticket_carrier=(
            frame[carrier].astype("string").str.strip().str.upper()
            if carrier
            else pd.Series(pd.NA, index=frame.index, dtype="string")
        ),
        fare=pd.to_numeric(frame[fare], errors="coerce"),
        fare_passengers=(
            pd.to_numeric(frame[passengers], errors="coerce").fillna(1)
            if passengers
            else 1.0
        ),
        db1b_distance=numeric(frame, "distance", np.nan, catalog),
    )
    return result.dropna(subset=["quarter", "airport_1", "airport_2", "fare"])
