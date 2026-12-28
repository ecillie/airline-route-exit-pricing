"""Route-quarter flight counts and the carrier crosswalk from on-time data."""

import logging
from pathlib import Path

import pandas as pd

from ...ingestion.common.manifest import read_manifest
from ...ingestion.common.periods import expand
from ...ingestion.on_time.download import FIRST_MONTH
from ...util.paths import raw_dir
from ..on_time import load_ontime

MERGE_KEYS = (
    "route",
    "airport_1",
    "airport_2",
    "year",
    "quarter",
    "carrier",
)

ONTIME_COLUMNS = (
    "year",
    "month",
    "marketing_carrier",
    "operating_carrier",
    "origin",
    "dest",
    "cancelled",
)

logger = logging.getLogger(__name__)


def build_ontime_route_quarters(
    raw_data_dir: str | Path | None = None,
    *,
    return_crosswalk: bool = False,
    on_time_dir: Path | None = None,
) -> pd.DataFrame | tuple[pd.DataFrame, pd.DataFrame]:
    raw_data_dir = raw_dir() if raw_data_dir is None else Path(raw_data_dir)
    folder = raw_data_dir / "on_time" if on_time_dir is None else on_time_dir
    newest = max([FIRST_MONTH, *read_manifest(folder)])
    cleaned_dfs = []

    logger.info("  On-Time months %s to %s", FIRST_MONTH, newest)
    if int(newest[-2:]) % 3:
        logger.warning(
            "  The last quarter is partial: On-Time ends at %s, so that quarter's rows hold "
            "only some of its months",
            newest,
        )

    for period in expand("month", FIRST_MONTH, newest):
        logger.info("  Loading On-Time %s...", period)

        raw = load_ontime(folder, period, columns=ONTIME_COLUMNS)
        raw = raw.rename(columns={"marketing_carrier": "carrier"})
        raw = raw.astype({"year": "int64", "month": "int64"})
        cleaned_dfs.append(clean_ontime_detail(raw))

    combined_df = pd.concat(
        cleaned_dfs,
        ignore_index=True,
    )

    detail_keys = [*MERGE_KEYS, "operating_carrier"]
    combined_df = combined_df.groupby(
        detail_keys,
        as_index=False,
        observed=True,
    ).agg(
        scheduled_flights=("scheduled_flights", "sum"),
        performed_flights=("performed_flights", "sum"),
        cancellations=("cancellations", "sum"),
    )
    marketing_df = aggregate_ontime_marketing(combined_df)
    carrier_crosswalk = build_carrier_crosswalk(combined_df)

    if return_crosswalk:
        return marketing_df, carrier_crosswalk
    return marketing_df


def clean_ontime_detail(
    df: pd.DataFrame,
) -> pd.DataFrame:
    df = df.copy()

    if "quarter" not in df.columns:
        df["quarter"] = (((df["month"] - 1) // 3) + 1).astype("int8")

    df["airport_1"] = df[["origin", "dest"]].min(axis=1)
    df["airport_2"] = df[["origin", "dest"]].max(axis=1)

    df["route"] = df["airport_1"] + "-" + df["airport_2"]

    if "flights" in df.columns:
        df["scheduled_flights"] = df["flights"]
    else:
        df["scheduled_flights"] = 1

    df["performed_flights"] = (df["cancelled"] == 0).astype("int8")

    route_quarter_carrier = df.groupby(
        [
            "route",
            "airport_1",
            "airport_2",
            "year",
            "quarter",
            "carrier",
            "operating_carrier",
        ],
        as_index=False,
        observed=True,
    ).agg(
        scheduled_flights=("scheduled_flights", "sum"),
        performed_flights=("performed_flights", "sum"),
        cancellations=("cancelled", "sum"),
    )

    return route_quarter_carrier


def aggregate_ontime_marketing(
    detail_df: pd.DataFrame,
) -> pd.DataFrame:
    return detail_df.groupby(
        list(MERGE_KEYS),
        as_index=False,
        observed=True,
    ).agg(
        scheduled_flights=("scheduled_flights", "sum"),
        performed_flights=("performed_flights", "sum"),
        cancellations=("cancellations", "sum"),
    )


def build_carrier_crosswalk(
    detail_df: pd.DataFrame,
) -> pd.DataFrame:
    operating_keys = [
        "route",
        "airport_1",
        "airport_2",
        "year",
        "quarter",
        "operating_carrier",
    ]
    crosswalk = detail_df.rename(columns={"carrier": "marketing_carrier"}).copy()
    crosswalk["attribution_flights"] = crosswalk["performed_flights"].astype("int64")

    performed_total = crosswalk.groupby(
        operating_keys,
        observed=True,
    )["performed_flights"].transform("sum")
    no_performed_service = performed_total.eq(0)
    crosswalk.loc[no_performed_service, "attribution_flights"] = crosswalk.loc[
        no_performed_service, "scheduled_flights"
    ]
    attribution_total = crosswalk.groupby(
        operating_keys,
        observed=True,
    )["attribution_flights"].transform("sum")
    crosswalk["attribution_share"] = (
        crosswalk["attribution_flights"] / attribution_total.replace(0, pd.NA)
    ).fillna(1.0)

    return crosswalk[operating_keys + ["marketing_carrier", "attribution_share"]]


def clean_ontime(df: pd.DataFrame) -> pd.DataFrame:
    return aggregate_ontime_marketing(clean_ontime_detail(df))
