"""Carrier-year money, workforce and fleet measures from Form 41 schedules."""

import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd

from ...ingestion.common.bts import clean_code
from ..b43 import load_b43
from ..p6 import load_p6
from ..p10 import load_p10
from ..p12 import load_p12
from .common import (
    carrier_filter,
    carrier_name,
    first_column,
    manifest_sources,
    numeric,
    year_filter,
)


def _domestic_rows(frame: pd.DataFrame) -> pd.DataFrame:
    region_col = first_column(frame, ("region", "entity"))
    if region_col is None:
        return frame
    values = clean_code(frame[region_col])
    domestic = values.isin({"D", "DOMESTIC"}) | values.str.contains("DOMESTIC", na=False)
    return frame.loc[domestic].copy() if domestic.any() else frame


_FORM41_ID_COLUMNS = ("year", "carrier", "carrier_name")


def _blank_as_missing(values: pd.Series) -> pd.Series:
    """Typed Parquet keeps an empty string where the CSV readers had a missing value."""
    return values.mask(values.eq(""))


def _load_form41_numeric(
    inputs: Sequence[str | Path] | None,
    *,
    load: Callable[..., pd.DataFrame],
    id_columns: Sequence[str],
    fields: dict[str, str],
    start_year: int | None,
    end_year: int | None,
    carriers: set[str] | None,
    quarterly_coverage_column: str | None,
) -> tuple[pd.DataFrame, int]:
    pieces: list[pd.DataFrame] = []
    rows_read = 0
    columns = [*id_columns, *fields.values()]
    for folder, year_key in manifest_sources(inputs, start_year, end_year):
        frame = load(folder, year_key, columns=columns)
        rows_read += len(frame)
        frame, year = year_filter(frame, start_year=start_year, end_year=end_year)
        frame = _domestic_rows(frame)
        year = year.loc[frame.index]
        if frame.empty:
            continue
        carrier = _blank_as_missing(clean_code(frame["carrier"]))
        clean = pd.DataFrame(
            {
                "carrier": carrier,
                "carrier_name": carrier_name(frame, carrier),
                "year": year,
                "_quarter": numeric(frame, ("quarter",)),
                **{name: numeric(frame, (column,)) for name, column in fields.items()},
            }
        )
        clean = carrier_filter(clean, carriers)
        if not clean.empty:
            pieces.append(clean)
    if not pieces:
        return pd.DataFrame(
            columns=pd.Index(["carrier", "carrier_name", "year", *fields])
        ), rows_read
    combined = pd.concat(pieces, ignore_index=True)
    keys = ["carrier", "carrier_name", "year"]
    result = combined.groupby(keys, observed=True)[list(fields)].sum(min_count=1).reset_index()
    if quarterly_coverage_column:
        coverage_series = cast(
            pd.Series,
            combined.groupby(keys, observed=True)["_quarter"].nunique(),
        )
        coverage = coverage_series.rename(quarterly_coverage_column).reset_index()
        result = result.merge(coverage, on=keys, how="left")
        incomplete = result[quarterly_coverage_column] < 4
        result.loc[incomplete, list(fields)] = np.nan
    return result, rows_read


def summarize_p12_carrier_years(
    inputs: Sequence[str | Path] | None,
    *,
    start_year: int | None,
    end_year: int | None,
    carriers: set[str] | None,
) -> tuple[pd.DataFrame, int]:
    frame, rows = _load_form41_numeric(
        inputs,
        load=load_p12,
        id_columns=_FORM41_ID_COLUMNS + ("quarter", "region"),
        fields={
            "operating_expense_usd": "op_expenses",
            "passenger_revenue_usd": "trans_rev_pax",
            "operating_revenue_usd": "op_revenues",
            "baggage_fees_usd": "prop_bag",
            "reservation_cancellation_fees_usd": "res_cancel_fees",
        },
        start_year=start_year,
        end_year=end_year,
        carriers=carriers,
        quarterly_coverage_column="p12_quarters",
    )
    money = [column for column in frame if column.endswith("_usd")]
    frame[money] = frame[money] * 1000
    return frame, rows


def summarize_p6_carrier_years(
    inputs: Sequence[str | Path] | None,
    *,
    start_year: int | None,
    end_year: int | None,
    carriers: set[str] | None,
) -> tuple[pd.DataFrame, int]:
    frame, rows = _load_form41_numeric(
        inputs,
        load=load_p6,
        id_columns=_FORM41_ID_COLUMNS + ("quarter", "region"),
        fields={"personnel_cost_usd": "salaries_benefits"},
        start_year=start_year,
        end_year=end_year,
        carriers=carriers,
        quarterly_coverage_column="p6_quarters",
    )
    if "personnel_cost_usd" in frame:
        frame["personnel_cost_usd"] *= 1000
    return frame, rows


def summarize_p10_carrier_years(
    inputs: Sequence[str | Path] | None,
    *,
    start_year: int | None,
    end_year: int | None,
    carriers: set[str] | None,
) -> tuple[pd.DataFrame, int]:
    frame, rows = _load_form41_numeric(
        inputs,
        load=load_p10,
        id_columns=_FORM41_ID_COLUMNS + ("entity",),
        fields={
            "total_employees": "total",
            "pilots_copilots": "pilots_copilots",
            "other_flight_personnel": "other_flt_pers",
        },
        start_year=start_year,
        end_year=end_year,
        carriers=carriers,
        quarterly_coverage_column=None,
    )
    if not frame.empty:
        frame["flight_crew_employees"] = frame[["pilots_copilots", "other_flight_personnel"]].sum(
            axis=1, min_count=1
        )
    return frame, rows


def _fleet_family(value: object) -> str:
    text = re.sub(r"[^A-Z0-9]+", "", str(value).upper())
    families = (
        "B717",
        "B737",
        "B747",
        "B757",
        "B767",
        "B777",
        "B787",
        "A220",
        "A300",
        "A310",
        "A320",
        "A330",
        "A340",
        "A350",
        "A380",
        "CRJ",
        "ERJ",
        "EMB",
        "E170",
        "E175",
        "E190",
        "E195",
        "MD80",
        "MD90",
        "DC9",
        "ATR",
        "DHC8",
    )
    family = next((name for name in families if name in text), None)
    if family is None:
        return text if len(text) > 0 else "UNKNOWN"
    return "EJET" if family in {"E170", "E175", "E190", "E195"} else family


def summarize_b43_carrier_years(
    inputs: Sequence[str | Path] | None,
    *,
    start_year: int | None,
    end_year: int | None,
    carriers: set[str] | None,
) -> tuple[pd.DataFrame, int]:
    pieces: list[pd.DataFrame] = []
    rows_read = 0
    columns = [
        *_FORM41_ID_COLUMNS,
        "tail_number",
        "model",
        "aircraft_status",
        "operating_status",
    ]
    for folder, year_key in manifest_sources(inputs, start_year, end_year):
        frame = load_b43(folder, year_key, columns=columns)
        rows_read += len(frame)
        frame, year = year_filter(frame, start_year=start_year, end_year=end_year)
        if frame.empty:
            continue
        carrier = _blank_as_missing(clean_code(frame["carrier"]))
        clean = pd.DataFrame(
            {
                "carrier": carrier,
                "carrier_name": carrier_name(frame, carrier),
                "year": year,
                "tail_number": _blank_as_missing(clean_code(frame["tail_number"])),
                "model": frame["model"],
            }
        )
        operating = clean_code(frame["operating_status"])
        recognized = operating.isin({"Y", "YES", "1", "ACTIVE", "OPERATING"})
        if recognized.any():
            clean = clean.loc[recognized]
        if not clean.empty:
            status = clean_code(frame.loc[clean.index, "aircraft_status"])
            inactive = status.str.contains("RETIRED|DESTROYED|SCRAPPED|STORED|INACTIVE", na=False)
            clean = clean.loc[~inactive]
        clean = carrier_filter(clean, carriers)
        clean = clean[clean["tail_number"].notna()]
        if not clean.empty:
            clean["fleet_family"] = clean["model"].map(_fleet_family)
            pieces.append(clean)
    columns = [
        "carrier",
        "carrier_name",
        "year",
        "aircraft_count",
        "fleet_uniformity_pct",
    ]
    if not pieces:
        return pd.DataFrame(columns=pd.Index(columns)), rows_read
    fleet = pd.concat(pieces, ignore_index=True).drop_duplicates(["carrier", "year", "tail_number"])
    keys = ["carrier", "carrier_name", "year"]
    counts = fleet.groupby(keys, observed=True).agg(aircraft_count=("tail_number", "nunique"))
    family_counts = fleet.groupby(keys + ["fleet_family"], observed=True)["tail_number"].nunique()
    most_common = family_counts.groupby(level=keys).max().rename("most_common_family_count")
    result = counts.join(most_common).reset_index()
    result["fleet_uniformity_pct"] = (
        result["most_common_family_count"] / result["aircraft_count"] * 100
    )
    return result[columns], rows_read
