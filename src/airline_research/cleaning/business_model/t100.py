"""Carrier-year network measures and busiest airports from T-100 segments."""

import calendar
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ...ingestion.common.bts import clean_code
from ..t100 import load_t100
from .common import carrier_filter, carrier_name, manifest_sources, numeric, year_filter

T100_COLUMNS = (
    "year",
    "class",
    "carrier",
    "carrier_name",
    "origin",
    "dest",
    "departures_performed",
    "seats",
    "passengers",
    "distance",
    "air_time",
)


def _days_in_year(year: pd.Series) -> pd.Series:
    return year.map(_calendar_days_in_year).astype(float)


def _calendar_days_in_year(value: int) -> int:
    return 366 if calendar.isleap(int(value)) else 365


def summarize_t100_carrier_years(
    inputs: Sequence[str | Path],
    *,
    start_year: int | None,
    end_year: int | None,
    carriers: set[str] | None,
    min_departures: float,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    sources = manifest_sources(inputs, start_year, end_year)
    if not sources:
        raise FileNotFoundError("No T-100 files were found.")
    pieces: list[pd.DataFrame] = []
    rows_read = 0
    rows_kept = 0
    for folder, year_key in sources:
        frame = load_t100(folder, year_key, columns=T100_COLUMNS)
        rows_read += len(frame)
        frame, year = year_filter(frame, start_year=start_year, end_year=end_year)
        if frame.empty:
            continue
        frame = frame[clean_code(frame["class"]).eq("F")].copy()
        year = year.loc[frame.index]
        carrier = clean_code(frame["carrier"])
        clean = pd.DataFrame(
            {
                "carrier": carrier,
                "carrier_name": carrier_name(frame, carrier),
                "year": year,
                "origin": clean_code(frame["origin"]),
                "destination": clean_code(frame["dest"]),
                "departures": numeric(frame, ("departures_performed",)),
                "seats": numeric(frame, ("seats",)),
                "passengers": numeric(frame, ("passengers",)),
                "distance": numeric(frame, ("distance",)),
                "air_time_minutes": numeric(frame, ("air_time",)),
            }
        )
        clean = carrier_filter(clean, carriers)
        clean = clean[
            clean["carrier"].notna()
            & clean["origin"].notna()
            & clean["destination"].notna()
            & clean["departures"].fillna(0).gt(0)
            & clean["distance"].fillna(0).gt(0)
        ].copy()
        if clean.empty:
            continue
        clean["asm"] = clean["seats"].fillna(0) * clean["distance"]
        clean["rpm"] = clean["passengers"].fillna(0) * clean["distance"]
        clean["departure_miles"] = clean["departures"] * clean["distance"]
        rows_kept += len(clean)
        pieces.append(clean)
    if not pieces:
        raise ValueError("No scheduled passenger T-100 records remained after filtering.")

    segments = pd.concat(pieces, ignore_index=True)
    keys = ["carrier", "carrier_name", "year", "origin", "destination"]
    segments = segments.groupby(keys, observed=True, as_index=False).agg(
        departures=("departures", "sum"),
        passengers=("passengers", "sum"),
        asm=("asm", "sum"),
        rpm=("rpm", "sum"),
        departure_miles=("departure_miles", "sum"),
        air_time_minutes=("air_time_minutes", "sum"),
    )

    carrier_keys = ["carrier", "carrier_name", "year"]
    totals = segments.groupby(carrier_keys, observed=True, as_index=False).agg(
        departures=("departures", "sum"),
        passengers=("passengers", "sum"),
        asm=("asm", "sum"),
        rpm=("rpm", "sum"),
        departure_miles=("departure_miles", "sum"),
        air_time_minutes=("air_time_minutes", "sum"),
        origin_airports=("origin", "nunique"),
    )
    served = pd.concat(
        [
            segments[carrier_keys + ["origin"]].rename(columns={"origin": "airport"}),
            segments[carrier_keys + ["destination"]].rename(columns={"destination": "airport"}),
        ],
        ignore_index=True,
    )
    destinations = (
        served.groupby(carrier_keys, observed=True)["airport"]
        .nunique()
        .rename("total_destinations")
        .reset_index()
    )
    totals = totals.merge(destinations, on=carrier_keys, how="left")
    totals = totals[totals["departures"] >= min_departures].copy()
    totals["days_in_year"] = _days_in_year(totals["year"])
    totals["network_density_departures_per_airport_day"] = (
        totals["departures"] / totals["origin_airports"] / totals["days_in_year"]
    )
    totals["average_sector_miles"] = totals["departure_miles"] / totals["departures"]
    totals["load_factor_pct"] = totals["rpm"] / totals["asm"] * 100
    totals["aircraft_hours"] = totals["air_time_minutes"] / 60

    airport_activity = segments.groupby(
        carrier_keys + ["origin"], observed=True, as_index=False
    ).agg(departures=("departures", "sum"))
    airport_activity = airport_activity.merge(totals[carrier_keys], on=carrier_keys, how="inner")
    airport_activity["airport_rank"] = airport_activity.groupby(carrier_keys, observed=True)[
        "departures"
    ].rank(method="first", ascending=False)
    top_airports = airport_activity[airport_activity["airport_rank"] <= 5].rename(
        columns={"origin": "airport"}
    )
    return (
        totals,
        top_airports.sort_values(carrier_keys + ["airport_rank"]),
        {"files": len(sources), "rows_read": rows_read, "rows_kept": rows_kept},
    )
