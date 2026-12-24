"""Airport-to-CBD distances for each carrier-year's busiest airports."""

from pathlib import Path

import numpy as np
import pandas as pd

from ...ingestion.common.bts import clean_code
from ...ingestion.common.manifest import read_manifest
from ...ingestion.custom.schema import PERIOD as CBD_PERIOD
from ..custom import load_cbd_distances


def match_cbd_distances(
    folder: str | Path | None,
    top_airports: pd.DataFrame,
) -> pd.DataFrame:
    columns = ["carrier", "year", "average_top5_airport_cbd_distance_miles"]
    if folder is None:
        return pd.DataFrame(columns=pd.Index(columns))
    folder = Path(folder).expanduser()
    if CBD_PERIOD not in read_manifest(folder):
        return pd.DataFrame(columns=pd.Index(columns))
    distances = load_cbd_distances(
        folder, columns=["carrier", "year", "airport", "distance_to_cbd_miles"]
    )
    clean = pd.DataFrame(
        {
            "carrier": clean_code(distances["carrier"]),
            "year": pd.to_numeric(distances["year"], errors="coerce").astype("Int64"),
            "airport": clean_code(distances["airport"]),
            "distance": pd.to_numeric(distances["distance_to_cbd_miles"], errors="coerce"),
        }
    )
    merged = top_airports.merge(clean, on=["carrier", "year", "airport"], how="left")
    grouped = merged.groupby(["carrier", "year"], observed=True).agg(
        average_top5_airport_cbd_distance_miles=("distance", "mean"),
        cbd_airports_present=("distance", "count"),
    )
    grouped.loc[
        grouped["cbd_airports_present"] < 5,
        "average_top5_airport_cbd_distance_miles",
    ] = np.nan
    return grouped.reset_index()[columns]


def cbd_template(top_airports: pd.DataFrame) -> pd.DataFrame:
    template = top_airports[
        ["carrier", "carrier_name", "year", "airport", "airport_rank", "departures"]
    ].copy()
    template["distance_to_cbd_miles"] = np.nan
    template["notes"] = ""
    return template
