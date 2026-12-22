"""Chunked loaders for operator- and marketing-carrier monthly route data."""

import argparse
from collections.abc import Iterable
from pathlib import Path
from typing import BinaryIO, cast

import pandas as pd

from ..ingestion.common.bts import normalize_columns
from ..ingestion.common.manifest import read_manifest
from ..ingestion.on_time import ON_TIME_SCHEMA, read_on_time
from ..ingestion.t100 import read_t100
from . import aggregation, source_service, standardization
from .config import (
    KNOWN_CARRIER_NAMES,
    MARKETING_ALIASES,
    OPTIONAL_COLUMNS,
    REQUIRED_COLUMNS,
)
from .domain import MonthlyExitOptions

T100_COLUMNS = frozenset(REQUIRED_COLUMNS | OPTIONAL_COLUMNS)
MARKETING_INPUT_COLUMNS = frozenset(
    alias for aliases in MARKETING_ALIASES.values() for alias in aliases
)


def _month_bound(value: str | None) -> pd.Period | None:
    return cast(pd.Period, pd.Period(value, freq="M")) if value else None


def selected_columns(all_columns: Iterable[object]) -> list[str]:
    return standardization.selected_columns(all_columns)


def read_csv_chunks(
    stream_or_path: str | Path | BinaryIO, *, chunksize: int = 250_000
) -> Iterable[pd.DataFrame]:
    header = pd.read_csv(stream_or_path, nrows=0)
    column_map = {str(column).strip().upper(): column for column in header.columns}
    columns = [column_map[column] for column in selected_columns(header.columns)]
    if not isinstance(stream_or_path, (str, Path)):
        stream_or_path.seek(0)
    yield from pd.read_csv(
        stream_or_path,
        usecols=pd.Index(columns),
        chunksize=chunksize,
        low_memory=False,
    )


def t100_years_in_range(folder: Path, start: pd.Period | None, end: pd.Period | None) -> list[str]:
    """Return the recorded T-100 years of ``folder`` overlapping the month range."""
    first = str(start.year) if start is not None else ""
    last = str(end.year) if end is not None else "9999"
    selected = [year for year in sorted(read_manifest(folder)) if first <= year <= last]
    if not selected:
        raise FileNotFoundError(f"No T-100 years in {folder} overlap the requested period.")
    return selected


def read_t100_year(folder: Path, year: str) -> Iterable[pd.DataFrame]:
    raw = read_t100(folder, [year], columns=sorted(T100_COLUMNS))
    yield _source_read_service().read_t100(raw)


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


def _resolve_marketing_columns(frame: pd.DataFrame) -> pd.DataFrame:
    return standardization.resolve_marketing_columns(frame)


def read_marketing_month(folder: Path, month: str) -> Iterable[pd.DataFrame]:
    raw = read_on_time(folder, [month], columns=_marketing_parquet_columns())
    yield _source_read_service().read_marketing(raw)


def _source_read_service() -> source_service.SourceReadService:
    return source_service.SourceReadService(
        normalize_columns=normalize_columns,
        select_t100_columns=selected_columns,
        resolve_marketing_columns=_resolve_marketing_columns,
    )


def standardize_chunk(
    frame: pd.DataFrame,
    *,
    directional: bool,
    service_classes: set[str] | None,
    start_month: pd.Period | None,
    end_month: pd.Period | None,
) -> pd.DataFrame:
    return standardization.standardize_t100_chunk(
        frame,
        directional=directional,
        service_classes=service_classes,
        start_month=start_month,
        end_month=end_month,
    )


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
    start = _month_bound(options.start_month)
    end = _month_bound(options.end_month)
    service_classes = (
        None
        if options.all_service_classes
        else frozenset(value.strip().upper() for value in options.service_classes)
    )
    source_options = source_service.T100SourceOptions(
        directional=options.directional,
        service_classes=service_classes,
        start=start,
        end=end,
    )
    pieces: list[pd.DataFrame] = []
    rows_read = 0
    for value in options.t100:
        folder = Path(value).expanduser()
        for year in t100_years_in_range(folder, start, end):
            source_pieces, source_rows = source_service.prepare_t100_source(
                folder / f"{year}.parquet",
                source_options,
                read_file=lambda _path, folder=folder, year=year: read_t100_year(folder, year),
                standardize=standardize_chunk,
                aggregate=aggregation.aggregate_t100_chunk,
            )
            pieces.extend(source_pieces)
            rows_read += source_rows
    if not pieces:
        raise ValueError("No qualifying T-100 records were found.")
    return (
        aggregation.combine_t100_pieces(pieces, options.min_active_departures),
        rows_read,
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
