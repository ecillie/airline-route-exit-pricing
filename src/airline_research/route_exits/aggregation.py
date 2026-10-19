"""Aggregate monthly T-100 and marketing-carrier source chunks."""

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd


def aggregate_t100_chunk(clean: pd.DataFrame) -> pd.DataFrame:
    keys = ["route", "airport_1", "airport_2", "carrier", "month"]
    return clean.groupby(keys, observed=True, as_index=False).agg(
        city_1=("city_1", "first"),
        city_2=("city_2", "first"),
        carrier_name=("carrier_name", "first"),
        departures=("departures", "sum"),
        seats=("seats", "sum"),
        passengers=("passengers", "sum"),
    )


def combine_t100_pieces(
    pieces: Sequence[pd.DataFrame], min_active_departures: float
) -> pd.DataFrame:
    keys = ["route", "airport_1", "airport_2", "carrier", "month"]
    combined = pd.concat(pieces, ignore_index=True)
    monthly = combined.groupby(keys, observed=True, as_index=False).agg(
        city_1=("city_1", "first"),
        city_2=("city_2", "first"),
        carrier_name=("carrier_name", "first"),
        departures=("departures", "sum"),
        seats=("seats", "sum"),
        passengers=("passengers", "sum"),
    )
    monthly["active"] = (monthly["departures"] >= min_active_departures) & (
        monthly["seats"] > 0
    )
    return monthly.sort_values(keys)


def aggregate_marketing_chunk(clean: pd.DataFrame) -> pd.DataFrame:
    detail_keys = ["route", "airport_1", "airport_2", "carrier", "operator", "month"]
    return clean.groupby(detail_keys, observed=True, as_index=False).agg(
        flights=("flights", "sum"),
        performed_flights=("performed_flights", "sum"),
    )


def combine_marketing_pieces(
    pieces: Sequence[pd.DataFrame],
    min_active_departures: float,
    carrier_names: Mapping[str, str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    detail_keys = ["route", "airport_1", "airport_2", "carrier", "operator", "month"]
    operator_detail = (
        pd.concat(pieces, ignore_index=True)
        .groupby(detail_keys, observed=True, as_index=False)
        .agg(
            flights=("flights", "sum"),
            performed_flights=("performed_flights", "sum"),
        )
    )
    monthly_keys = ["route", "airport_1", "airport_2", "carrier", "month"]
    monthly = operator_detail.groupby(monthly_keys, observed=True, as_index=False).agg(
        departures=("performed_flights", "sum"),
        scheduled_flights=("flights", "sum"),
    )
    monthly["carrier_name"] = monthly["carrier"].map(carrier_names)
    monthly["city_1"] = pd.NA
    monthly["city_2"] = pd.NA
    monthly["seats"] = np.nan
    monthly["passengers"] = np.nan
    monthly["active"] = monthly["departures"] >= min_active_departures
    return monthly.sort_values(monthly_keys), operator_detail
