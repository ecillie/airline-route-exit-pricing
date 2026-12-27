"""Route-quarter T-100 capacity, attributed to marketing carriers."""

import logging
from pathlib import Path

import pandas as pd

from ...ingestion.common.periods import expand
from ...util.paths import raw_dir
from ..t100 import load_t100
from .on_time import MERGE_KEYS

T100_COLUMNS = (
    "year",
    "quarter",
    "origin",
    "dest",
    "carrier",
    "departures_performed",
    "departures_scheduled",
    "seats",
    "passengers",
    "distance",
    "payload",
)

logger = logging.getLogger(__name__)


def build_t100_route_quarters(
    raw_data_dir: str | Path | None = None,
) -> pd.DataFrame:
    raw_data_dir = raw_dir() if raw_data_dir is None else Path(raw_data_dir)
    folder = raw_data_dir / "t100"
    cleaned_dfs = []

    for year in expand("year", "2021", "2025"):
        logger.info("  Loading T100 %s...", year)

        raw = load_t100(folder, year, columns=T100_COLUMNS)
        raw = raw.astype({"year": "int64", "quarter": "int64"})
        cleaned_dfs.append(clean_t100(raw))

    return pd.concat(
        cleaned_dfs,
        ignore_index=True,
    )


def clean_t100(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    df["airport_1"] = df[["origin", "dest"]].min(axis=1)
    df["airport_2"] = df[["origin", "dest"]].max(axis=1)

    df["route"] = df["airport_1"] + "-" + df["airport_2"]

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
        departures=("departures_performed", "sum"),
        scheduled_departures=("departures_scheduled", "sum"),
        seats=("seats", "sum"),
        t100_passengers=("passengers", "sum"),
        t100_distance=("distance", "mean"),
        payload=("payload", "mean"),
    )

    return route_quarter_carrier


def attribute_t100_to_marketing(
    t100_df: pd.DataFrame,
    carrier_crosswalk: pd.DataFrame,
) -> pd.DataFrame:
    operating_keys = [
        "route",
        "airport_1",
        "airport_2",
        "year",
        "quarter",
        "operating_carrier",
    ]
    totals = [
        "departures",
        "scheduled_departures",
        "seats",
        "t100_passengers",
    ]

    t100 = t100_df.rename(columns={"carrier": "operating_carrier"})
    attributed = t100.merge(
        carrier_crosswalk,
        on=operating_keys,
        how="left",
        validate="one_to_many",
    )

    matched = attributed["marketing_carrier"].notna()
    attributed["carrier"] = attributed["marketing_carrier"].fillna(attributed["operating_carrier"])
    attributed["attribution_share"] = attributed["attribution_share"].fillna(1.0)

    for column in totals:
        attributed[column] = attributed[column] * attributed["attribution_share"]

    direct = matched & (attributed["operating_carrier"] == attributed["carrier"])
    crosswalk = matched & ~direct
    unmatched = ~matched
    attributed["t100_direct_departures"] = attributed["departures"].where(direct, 0.0)
    attributed["t100_crosswalk_departures"] = attributed["departures"].where(crosswalk, 0.0)
    attributed["t100_unmapped_departures"] = attributed["departures"].where(unmatched, 0.0)

    metric_weight = attributed["departures"].where(
        attributed["departures"] > 0,
        attributed["scheduled_departures"],
    )
    attributed["_metric_weight"] = metric_weight
    for column in ["t100_distance", "payload"]:
        attributed[f"_{column}_weighted"] = attributed[column] * metric_weight

    grouped = attributed.groupby(
        list(MERGE_KEYS),
        as_index=False,
        observed=True,
    ).agg(
        departures=("departures", "sum"),
        scheduled_departures=("scheduled_departures", "sum"),
        seats=("seats", "sum"),
        t100_passengers=("t100_passengers", "sum"),
        _metric_weight=("_metric_weight", "sum"),
        _t100_distance_weighted=("_t100_distance_weighted", "sum"),
        _payload_weighted=("_payload_weighted", "sum"),
        t100_direct_departures=("t100_direct_departures", "sum"),
        t100_crosswalk_departures=("t100_crosswalk_departures", "sum"),
        t100_unmapped_departures=("t100_unmapped_departures", "sum"),
        t100_source_rows=("operating_carrier", "size"),
    )

    denominator = grouped["_metric_weight"].replace(0, pd.NA)
    grouped["t100_distance"] = grouped.pop("_t100_distance_weighted") / denominator
    grouped["payload"] = grouped.pop("_payload_weighted") / denominator
    grouped.drop(columns="_metric_weight", inplace=True)

    has_direct = grouped["t100_direct_departures"] > 0
    has_crosswalk = grouped["t100_crosswalk_departures"] > 0
    has_unmapped = grouped["t100_unmapped_departures"] > 0
    grouped["t100_attribution_method"] = "direct"
    grouped.loc[has_crosswalk & ~has_direct, "t100_attribution_method"] = "operator_crosswalk"
    grouped.loc[has_crosswalk & has_direct, "t100_attribution_method"] = "mixed"
    grouped.loc[has_unmapped, "t100_attribution_method"] = "unmapped_operator"

    return grouped
