"""Route-quarter passengers and fares from DB1B."""

import logging
from pathlib import Path

import pandas as pd

from ...ingestion.common.periods import expand
from ...util.paths import raw_dir
from ..db1b import load_db1b

DB1B_COLUMNS = (
    "year",
    "quarter",
    "origin",
    "dest",
    "carrier",
    "passengers",
    "mkt_fare",
    "mkt_distance",
    "mkt_coupons",
)

logger = logging.getLogger(__name__)


def build_db1b_route_quarters(
    raw_data_dir: str | Path | None = None,
) -> pd.DataFrame:
    raw_data_dir = raw_dir() if raw_data_dir is None else Path(raw_data_dir)
    folder = raw_data_dir / "db1b"
    cleaned_dfs = []

    for period in expand("quarter", "2021Q1", "2025Q2"):
        logger.info("  Loading DB1B %s Q%s...", period[:4], period[-1])

        raw = load_db1b(folder, period, columns=DB1B_COLUMNS)
        raw = raw.astype({"year": "int64", "quarter": "int64"})
        cleaned_dfs.append(clean_db1b(raw))

    return pd.concat(
        cleaned_dfs,
        ignore_index=True,
    )


def clean_db1b(df: pd.DataFrame) -> pd.DataFrame:
    df = df.loc[df["mkt_coupons"].eq(1)].copy()

    df["airport_1"] = df[["origin", "dest"]].min(axis=1)
    df["airport_2"] = df[["origin", "dest"]].max(axis=1)

    df["route"] = df["airport_1"] + "-" + df["airport_2"]

    df["fare_weighted"] = df["mkt_fare"] * df["passengers"]

    route_quarter_carrier = df.groupby(
        [
            "route",
            "airport_1",
            "airport_2",
            "year",
            "quarter",
            "carrier",
        ],
        as_index=False,
        observed=True,
    ).agg(
        db1b_passengers=("passengers", "sum"),
        fare_weighted=("fare_weighted", "sum"),
        db1b_distance=("mkt_distance", "mean"),
    )

    route_quarter_carrier["avg_fare"] = route_quarter_carrier[
        "fare_weighted"
    ] / route_quarter_carrier["db1b_passengers"].replace(0, pd.NA)

    route_quarter_carrier.drop(
        columns="fare_weighted",
        inplace=True,
    )

    return route_quarter_carrier
