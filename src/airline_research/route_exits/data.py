"""Chunked loaders for operator- and marketing-carrier monthly route data."""

import argparse
from collections.abc import Iterable
from pathlib import Path
from typing import cast

import pandas as pd

from ..cleaning.route_exits import load_operator_monthly_routes
from ..ingestion.common.manifest import read_manifest
from ..ingestion.on_time import ON_TIME_SCHEMA, read_on_time
from . import aggregation, source_service, standardization
from .config import KNOWN_CARRIER_NAMES, MARKETING_ALIASES
from .domain import MonthlyExitOptions

MARKETING_INPUT_COLUMNS = frozenset(
    alias for aliases in MARKETING_ALIASES.values() for alias in aliases
)


def _month_bound(value: str | None) -> pd.Period | None:
    return cast(pd.Period, pd.Period(value, freq="M")) if value else None


def on_time_months_in_range(
    folder: Path, start: pd.Period | None, end: pd.Period | None
) -> list[str]:
    """Return the recorded on-time months of ``folder`` inside the month range, oldest first."""
    first = str(start) if start is not None else ""
    last = str(end) if end is not None else "9999-99"
    selected = [month for month in sorted(read_manifest(folder)) if first <= month <= last]
    if not selected:
        raise FileNotFoundError(f"No on-time months in {folder} overlap the requested period.")
    return selected


def _marketing_parquet_columns() -> list[str]:
    return [name for name in ON_TIME_SCHEMA.names if name in MARKETING_INPUT_COLUMNS]


def read_marketing_month(folder: Path, month: str) -> Iterable[pd.DataFrame]:
    raw = read_on_time(folder, [month], columns=_marketing_parquet_columns())
    yield standardization.resolve_marketing_columns(raw)


def first_nonempty(values: pd.Series):
    values = values.dropna()
    if values.empty:
        return pd.NA
    nonempty = values[values.astype(str).str.len() > 0]
    return nonempty.iloc[0] if len(nonempty) else pd.NA


def load_monthly_routes(args: argparse.Namespace) -> tuple[pd.DataFrame, int]:
    return load_monthly_routes_with_options(
        MonthlyExitOptions(
            t100=tuple(args.t100),
            all_service_classes=args.all_service_classes,
            service_classes=tuple(args.service_classes),
            directional=args.directional,
            start_month=args.start_month,
            end_month=args.end_month,
            min_active_departures=args.min_active_departures,
        )
    )


def load_monthly_routes_with_options(
    options: MonthlyExitOptions,
) -> tuple[pd.DataFrame, int]:
    return load_operator_monthly_routes(
        options.t100,
        start=_month_bound(options.start_month),
        end=_month_bound(options.end_month),
        service_classes=None if options.all_service_classes else options.service_classes,
        directional=options.directional,
        min_active_departures=options.min_active_departures,
    )


def _standardize_marketing_chunk(
    raw: pd.DataFrame,
    *,
    directional: bool,
    start: pd.Period | None,
    end: pd.Period | None,
) -> pd.DataFrame:
    return standardization.standardize_marketing_chunk(
        raw, directional=directional, start=start, end=end
    )


def _marketing_month_pieces(
    folder: Path, month: str, directional: bool, start: pd.Period | None, end: pd.Period | None
):
    options = source_service.MarketingSourceOptions(directional=directional, start=start, end=end)
    return source_service.prepare_marketing_source(
        folder / f"{month}.parquet",
        options,
        read_file=lambda _path: read_marketing_month(folder, month),
        standardize=_standardize_marketing_chunk,
        aggregate=aggregation.aggregate_marketing_chunk,
    )


def load_marketing_monthly_routes(
    args: argparse.Namespace,
) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    return load_marketing_monthly_routes_with_options(
        MonthlyExitOptions(
            marketing_data=args.marketing_data,
            directional=args.directional,
            start_month=args.start_month,
            end_month=args.end_month,
            min_active_departures=args.min_active_departures,
        )
    )


def load_marketing_monthly_routes_with_options(
    options: MonthlyExitOptions,
) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    start = _month_bound(options.start_month)
    end = _month_bound(options.end_month)
    pieces: list[pd.DataFrame] = []
    rows_read = 0
    folder = Path(options.marketing_data).expanduser()
    for month in on_time_months_in_range(folder, start, end):
        source_pieces, source_rows = _marketing_month_pieces(
            folder, month, options.directional, start, end
        )
        pieces.extend(source_pieces)
        rows_read += source_rows
    if not pieces:
        raise ValueError("No usable marketing-carrier records were found.")
    monthly, operator_detail = aggregation.combine_marketing_pieces(
        pieces, options.min_active_departures, KNOWN_CARRIER_NAMES
    )
    return monthly, operator_detail, rows_read
