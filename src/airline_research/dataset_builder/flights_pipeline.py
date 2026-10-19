import argparse
import zipfile
from collections.abc import Sequence
from pathlib import Path
from types import MappingProxyType

import pandas as pd

from ..paths import resolve_legacy_default_path
from .commands.domain import (
    FlightBuildOptions,
    default_combined_output_path,
    default_raw_data_dir,
)
from .commands.use_cases import (
    FlightBuildDependencies,
    run_flight_build,
)

PROJECT_ROOT = Path(__file__).absolute().parents[3]
DEFAULT_RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "output" / "combined_flight_data.xlsx"

MERGE_KEYS = (
    "route",
    "airport_1",
    "airport_2",
    "year",
    "quarter",
    "carrier",
)


T100_COLUMNS = (
    "YEAR",
    "QUARTER",
    "ORIGIN",
    "DEST",
    "UNIQUE_CARRIER",
    "DEPARTURES_PERFORMED",
    "DEPARTURES_SCHEDULED",
    "SEATS",
    "PASSENGERS",
    "DISTANCE",
    "PAYLOAD",
)

DB1B_COLUMNS = (
    "Year",
    "Quarter",
    "Origin",
    "Dest",
    "TkCarrier",
    "Passengers",
    "MktFare",
    "MktDistance",
    "MktCoupons",
)

ONTIME_ALIASES = MappingProxyType(
    {
        "year": ("Year", "YEAR"),
        "quarter": ("Quarter", "QUARTER"),
        "month": ("Month", "MONTH"),
        "carrier": (
            "IATA_Code_Marketing_Airline",
            "MKT_UNIQUE_CARRIER",
        ),
        "operating_carrier": (
            "IATA_Code_Operating_Airline",
            "OP_UNIQUE_CARRIER",
        ),
        "origin": ("Origin", "ORIGIN"),
        "dest": ("Dest", "DEST"),
        "cancelled": ("Cancelled", "CANCELLED"),
        "flights": ("Flights",),
        "distance": ("Distance", "DISTANCE"),
    }
)


def flight_pipeline(
    raw_data_dir: str | Path = DEFAULT_RAW_DATA_DIR,
) -> pd.DataFrame:
    raw_data_dir = resolve_legacy_default_path(
        raw_data_dir, DEFAULT_RAW_DATA_DIR, "data", "raw"
    )

    print("Loading On-Time data...")
    ontime_df, carrier_crosswalk = load_ontime(
        raw_data_dir,
        return_crosswalk=True,
    )
    print(f"On-Time cleaned: {ontime_df.shape}")

    print("Loading T100 data...")
    t100_operating = load_t100(raw_data_dir)
    t100_df = attribute_t100_to_marketing(
        t100_operating,
        carrier_crosswalk,
    )
    print(f"T100 cleaned: {t100_df.shape}")

    print("Loading DB1B data...")
    db1b_df = load_db1b(raw_data_dir)
    print(f"DB1B cleaned: {db1b_df.shape}")

    print("Merging datasets...")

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
        (merged_df["year"] < 2025)
        | ((merged_df["year"] == 2025) & (merged_df["quarter"] <= 2))
    ).astype("int8")

    return merged_df


def _source_summary(path, kind):
    from ..gathering.summaries import prepared

    def build():
        if kind == "ontime":
            return clean_ontime_detail(load_ontime_file(path))
        columns = T100_COLUMNS if kind == "t100" else DB1B_COLUMNS
        clean = clean_t100 if kind == "t100" else clean_db1b
        return clean(unzip_to_df(path, usecols=list(columns)))

    return prepared(path, "combined." + kind, {}, build)


def load_t100(
    raw_data_dir: str | Path = DEFAULT_RAW_DATA_DIR,
) -> pd.DataFrame:
    raw_data_dir = resolve_legacy_default_path(
        raw_data_dir, DEFAULT_RAW_DATA_DIR, "data", "raw"
    )
    cleaned_dfs = []

    for year in range(2021, 2026):
        path = raw_data_dir / "t100" / f"T100_Domestic_Segment_{year}.zip"

        print(f"  Loading T100 {year}...")

        cleaned_dfs.append(_source_summary(path, "t100"))

    return pd.concat(
        cleaned_dfs,
        ignore_index=True,
    )


def clean_t100(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    df["airport_1"] = df[["ORIGIN", "DEST"]].min(axis=1)
    df["airport_2"] = df[["ORIGIN", "DEST"]].max(axis=1)

    df["route"] = df["airport_1"] + "-" + df["airport_2"]

    route_quarter_carrier = df.groupby(
        [
            "route",
            "airport_1",
            "airport_2",
            "YEAR",
            "QUARTER",
            "UNIQUE_CARRIER",
        ],
        as_index=False,
        observed=True,
    ).agg(
        departures=("DEPARTURES_PERFORMED", "sum"),
        scheduled_departures=("DEPARTURES_SCHEDULED", "sum"),
        seats=("SEATS", "sum"),
        t100_passengers=("PASSENGERS", "sum"),
        t100_distance=("DISTANCE", "mean"),
        payload=("PAYLOAD", "mean"),
    )

    route_quarter_carrier.rename(
        columns={
            "YEAR": "year",
            "QUARTER": "quarter",
            "UNIQUE_CARRIER": "carrier",
        },
        inplace=True,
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
    attributed["carrier"] = attributed["marketing_carrier"].fillna(
        attributed["operating_carrier"]
    )
    attributed["attribution_share"] = attributed["attribution_share"].fillna(1.0)

    for column in totals:
        attributed[column] = attributed[column] * attributed["attribution_share"]

    direct = matched & (attributed["operating_carrier"] == attributed["carrier"])
    crosswalk = matched & ~direct
    unmatched = ~matched
    attributed["t100_direct_departures"] = attributed["departures"].where(direct, 0.0)
    attributed["t100_crosswalk_departures"] = attributed["departures"].where(
        crosswalk, 0.0
    )
    attributed["t100_unmapped_departures"] = attributed["departures"].where(
        unmatched, 0.0
    )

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
    grouped.loc[has_crosswalk & ~has_direct, "t100_attribution_method"] = (
        "operator_crosswalk"
    )
    grouped.loc[has_crosswalk & has_direct, "t100_attribution_method"] = "mixed"
    grouped.loc[has_unmapped, "t100_attribution_method"] = "unmapped_operator"

    return grouped


def load_db1b(
    raw_data_dir: str | Path = DEFAULT_RAW_DATA_DIR,
) -> pd.DataFrame:
    raw_data_dir = resolve_legacy_default_path(
        raw_data_dir, DEFAULT_RAW_DATA_DIR, "data", "raw"
    )
    cleaned_dfs = []

    for year in range(2021, 2026):
        max_quarter = 2 if year == 2025 else 4

        for quarter in range(1, max_quarter + 1):
            path = raw_data_dir / "db1b" / f"DB1BMarket_{year}Q{quarter}.zip"

            print(f"  Loading DB1B {year} Q{quarter}...")

            cleaned_dfs.append(_source_summary(path, "db1b"))

    return pd.concat(
        cleaned_dfs,
        ignore_index=True,
    )


def clean_db1b(df: pd.DataFrame) -> pd.DataFrame:
    df = df.loc[df["MktCoupons"].eq(1)].copy()

    df["airport_1"] = df[["Origin", "Dest"]].min(axis=1)
    df["airport_2"] = df[["Origin", "Dest"]].max(axis=1)

    df["route"] = df["airport_1"] + "-" + df["airport_2"]

    df["fare_weighted"] = df["MktFare"] * df["Passengers"]

    route_quarter_carrier = df.groupby(
        [
            "route",
            "airport_1",
            "airport_2",
            "Year",
            "Quarter",
            "TkCarrier",
        ],
        as_index=False,
        observed=True,
    ).agg(
        db1b_passengers=("Passengers", "sum"),
        fare_weighted=("fare_weighted", "sum"),
        db1b_distance=("MktDistance", "mean"),
    )

    route_quarter_carrier["avg_fare"] = route_quarter_carrier[
        "fare_weighted"
    ] / route_quarter_carrier["db1b_passengers"].replace(0, pd.NA)

    route_quarter_carrier.drop(
        columns="fare_weighted",
        inplace=True,
    )

    route_quarter_carrier.rename(
        columns={
            "Year": "year",
            "Quarter": "quarter",
            "TkCarrier": "carrier",
        },
        inplace=True,
    )

    return route_quarter_carrier


def load_ontime(
    raw_data_dir: str | Path = DEFAULT_RAW_DATA_DIR,
    *,
    return_crosswalk: bool = False,
) -> pd.DataFrame | tuple[pd.DataFrame, pd.DataFrame]:
    raw_data_dir = resolve_legacy_default_path(
        raw_data_dir, DEFAULT_RAW_DATA_DIR, "data", "raw"
    )
    cleaned_dfs = []

    for year in range(2021, 2026):
        for month in range(1, 13):
            path = (
                raw_data_dir
                / "marketing_on_time"
                / f"Marketing_Carrier_On_Time_{year}_{month}.zip"
            )

            print(f"  Loading On-Time {year}-{month:02d}...")

            cleaned_dfs.append(_source_summary(path, "ontime"))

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


def load_ontime_file(
    zip_path: str | Path,
) -> pd.DataFrame:
    from ..gathering.cache import columns, managed, read_chunks

    if managed(zip_path):
        available = {
            column.strip(): column for column in columns(zip_path, first_csv=True)
        }
        resolved = {}
        for logical_name, aliases in ONTIME_ALIASES.items():
            match = next((alias for alias in aliases if alias in available), None)
            if match is None:
                if logical_name in {"quarter", "flights", "distance"}:
                    continue
                raise ValueError(
                    f"Could not resolve On-Time column '{logical_name}' in {Path(zip_path).name}.\n"
                    f"Expected one of: {aliases}\nAvailable columns: {list(available)}"
                )
            resolved[logical_name] = match
        frame = next(
            read_chunks(
                zip_path,
                chunksize=None,
                first_csv=True,
                exact_columns=list(resolved.values()),
            )
        )
        frame.columns = frame.columns.str.strip()
        return frame.rename(
            columns={actual: logical for logical, actual in resolved.items()}
        )
    with zipfile.ZipFile(zip_path, "r") as zip_ref:
        csv_files = [
            file for file in zip_ref.namelist() if file.lower().endswith(".csv")
        ]

        if not csv_files:
            raise ValueError(f"No CSV file found in ZIP archive: {zip_path}")

        csv_name = csv_files[0]

        with zip_ref.open(csv_name) as csv_file:
            header = pd.read_csv(
                csv_file,
                nrows=0,
            )

        available_columns = {column.strip(): column for column in header.columns}

        resolved = {}

        optional_columns = {
            "quarter",
            "flights",
            "distance",
        }

        for logical_name, aliases in ONTIME_ALIASES.items():
            match = next(
                (alias for alias in aliases if alias in available_columns),
                None,
            )

            if match is None:
                if logical_name in optional_columns:
                    continue

                raise ValueError(
                    f"Could not resolve On-Time column "
                    f"'{logical_name}' in {Path(zip_path).name}.\n"
                    f"Expected one of: {aliases}\n"
                    f"Available columns: "
                    f"{list(available_columns.keys())}"
                )

            resolved[logical_name] = match

        columns_to_read = [available_columns[column] for column in resolved.values()]

        with zip_ref.open(csv_name) as csv_file:
            df = pd.read_csv(
                csv_file,
                usecols=pd.Index(columns_to_read),
                low_memory=False,
            )

    df.columns = df.columns.str.strip()

    rename_map = {
        actual_name: logical_name for logical_name, actual_name in resolved.items()
    }

    df.rename(
        columns=rename_map,
        inplace=True,
    )

    return df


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


def unzip_to_df(
    zip_path: str | Path,
    usecols: list[str] | None = None,
) -> pd.DataFrame:
    from ..gathering.cache import managed, read_chunks

    if managed(zip_path):
        frame = next(
            read_chunks(zip_path, chunksize=None, first_csv=True, exact_columns=usecols)
        )
        frame.columns = frame.columns.str.strip()
        return frame
    with zipfile.ZipFile(zip_path, "r") as zip_ref:
        csv_files = [
            file for file in zip_ref.namelist() if file.lower().endswith(".csv")
        ]

        if not csv_files:
            raise ValueError(f"No CSV file found in ZIP archive: {zip_path}")

        csv_name = csv_files[0]

        with zip_ref.open(csv_name) as csv_file:
            header = pd.read_csv(
                csv_file,
                nrows=0,
            )

        actual_columns = {column.strip(): column for column in header.columns}

        if usecols is not None:
            missing_columns = [
                column for column in usecols if column not in actual_columns
            ]

            if missing_columns:
                raise ValueError(
                    f"Missing columns in {Path(zip_path).name}: "
                    f"{missing_columns}\n"
                    f"Available columns: "
                    f"{list(actual_columns.keys())}"
                )

            columns_to_read = [actual_columns[column] for column in usecols]

        else:
            columns_to_read = None

        with zip_ref.open(csv_name) as csv_file:
            df = pd.read_csv(
                csv_file,
                usecols=(
                    pd.Index(columns_to_read) if columns_to_read is not None else None
                ),
                low_memory=False,
            )

    df.columns = df.columns.str.strip()

    return df


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build the combined flight panel")
    parser.add_argument("--raw-data-dir", type=Path, default=default_raw_data_dir())
    parser.add_argument(
        "--output-path",
        type=Path,
        default=default_combined_output_path(),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    options = FlightBuildOptions(
        raw_data_dir=args.raw_data_dir,
        output_path=args.output_path,
    )
    run_flight_build(options, FlightBuildDependencies(build=flight_pipeline))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
