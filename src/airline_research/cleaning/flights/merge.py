"""Merge the on-time, T-100 and DB1B route-quarters."""

import logging
from pathlib import Path

import pandas as pd

from ...util.paths import raw_dir
from .db1b import build_db1b_route_quarters
from .on_time import MERGE_KEYS, build_ontime_route_quarters
from .t100 import attribute_t100_to_marketing, build_t100_route_quarters

logger = logging.getLogger(__name__)


def flight_pipeline(
    raw_data_dir: str | Path | None = None,
    *,
    on_time_dir: Path | None = None,
) -> pd.DataFrame:
    raw_data_dir = raw_dir() if raw_data_dir is None else Path(raw_data_dir)

    logger.info("Loading On-Time data...")
    ontime_df, carrier_crosswalk = build_ontime_route_quarters(
        raw_data_dir,
        return_crosswalk=True,
        on_time_dir=on_time_dir,
    )
    logger.info("On-Time cleaned: %s", ontime_df.shape)

    logger.info("Loading T100 data...")
    t100_operating = build_t100_route_quarters(raw_data_dir)
    t100_df = attribute_t100_to_marketing(
        t100_operating,
        carrier_crosswalk,
    )
    logger.info("T100 cleaned: %s", t100_df.shape)

    logger.info("Loading DB1B data...")
    db1b_df = build_db1b_route_quarters(raw_data_dir)
    logger.info("DB1B cleaned: %s", db1b_df.shape)

    logger.info("Merging datasets...")

    final_df = merge_datasets(
        ontime_df=ontime_df,
        t100_df=t100_df,
        db1b_df=db1b_df,
    )

    return final_df


def merge_datasets(
    ontime_df: pd.DataFrame,
    t100_df: pd.DataFrame,
    db1b_df: pd.DataFrame,
) -> pd.DataFrame:
    merged_df = pd.merge(
        ontime_df,
        t100_df,
        how="left",
        on=list(MERGE_KEYS),
        validate="one_to_one",
        indicator="_t100_merge",
    )

    merged_df["t100_matched"] = merged_df.pop("_t100_merge").eq("both").astype("int8")

    merged_df = pd.merge(
        merged_df,
        db1b_df,
        how="left",
        on=list(MERGE_KEYS),
        validate="one_to_one",
        indicator="_db1b_merge",
    )

    merged_df["db1b_matched"] = merged_df.pop("_db1b_merge").eq("both").astype("int8")
    merged_df["db1b_in_coverage"] = (
        (merged_df["year"] < 2025) | ((merged_df["year"] == 2025) & (merged_df["quarter"] <= 2))
    ).astype("int8")

    return merged_df
