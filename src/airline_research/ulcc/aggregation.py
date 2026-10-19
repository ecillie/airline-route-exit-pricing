"""Preserve quarterly ULCC batch and cross-source aggregation arithmetic."""

import numpy as np
import pandas as pd


def aggregate_t100(t100: pd.DataFrame) -> pd.DataFrame:
    keys = ["market", "airport_1", "airport_2", "carrier", "quarter"]
    grouped = (
        t100.groupby(keys, observed=True, as_index=False)
        .agg(
            departures=("departures", "sum"),
            seats=("seats", "sum"),
            passengers=("passengers", "sum"),
            distance=("distance", "mean"),
            arr_delay_total=("arr_delay", "sum"),
            cancellations=("cancelled", "sum"),
        )
        .sort_values(keys)
    )
    grouped["active"] = (
        (grouped["departures"] > 0)
        | (grouped["seats"] > 0)
        | (grouped["passengers"] > 0)
    )
    return grouped


def combine_t100_pieces(pieces: list[pd.DataFrame]) -> pd.DataFrame:
    combined = pd.concat(pieces, ignore_index=True)
    keys = ["market", "airport_1", "airport_2", "carrier", "quarter"]
    final = (
        combined.groupby(keys, observed=True, as_index=False)
        .agg(
            departures=("departures", "sum"),
            seats=("seats", "sum"),
            passengers=("passengers", "sum"),
            distance=("distance", "mean"),
            arr_delay_total=("arr_delay_total", "sum"),
            cancellations=("cancellations", "sum"),
        )
        .sort_values(keys)
    )
    final["active"] = (
        (final["departures"] > 0) | (final["seats"] > 0) | (final["passengers"] > 0)
    )
    return final


def aggregate_db1b_chunk(
    standardized: pd.DataFrame, fare_min: float, fare_max: float
) -> pd.DataFrame | None:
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
    return clean.groupby(
        ["market", "airport_1", "airport_2", "quarter"],
        observed=True,
        as_index=False,
    ).agg(
        fare_weight=("fare_weight", "sum"),
        sampled_passengers=("fare_passengers", "sum"),
        db1b_records=("fare", "size"),
        distance_weight=("distance_weight", "sum"),
        distance_passengers=("distance_passengers", "sum"),
    )


def combine_db1b_pieces(pieces: list[pd.DataFrame]) -> pd.DataFrame:
    combined = pd.concat(pieces, ignore_index=True)
    final = combined.groupby(
        ["market", "airport_1", "airport_2", "quarter"],
        observed=True,
        as_index=False,
    ).agg(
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


def aggregate_db1b(
    db1b: pd.DataFrame, fare_min: float, fare_max: float
) -> pd.DataFrame:
    clean = db1b[
        db1b["fare"].between(fare_min, fare_max, inclusive="both")
        & (db1b["fare_passengers"] > 0)
    ].copy()
    clean["fare_weight"] = clean["fare"] * clean["fare_passengers"]
    grouped = clean.groupby(
        ["market", "airport_1", "airport_2", "quarter"],
        observed=True,
        as_index=False,
    ).agg(
        fare_weight=("fare_weight", "sum"),
        sampled_passengers=("fare_passengers", "sum"),
        median_fare=("fare", "median"),
        db1b_records=("fare", "size"),
        db1b_distance=("db1b_distance", "mean"),
    )
    grouped["average_fare"] = grouped["fare_weight"] / grouped["sampled_passengers"]
    grouped["log_average_fare"] = np.log(grouped["average_fare"])
    return grouped.drop(columns="fare_weight")
