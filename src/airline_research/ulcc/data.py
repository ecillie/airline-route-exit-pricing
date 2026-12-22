"""Chunked input loading and standardization for the quarterly ULCC pipeline."""

from collections.abc import Iterable, Sequence
from pathlib import Path

import pandas as pd

from ..ingestion.common.bts import discover_files, normalize_column_name, read_table_chunks
from ..ingestion.db1b import DB1B_SCHEMA, read_db1b
from ..ingestion.t100 import T100_SCHEMA, read_t100
from . import aggregation, source_service, standardization
from .source_selection import db1b_periods_in_range, t100_years_in_range
from .source_selection import files_for_quarter_range as select_files_for_quarter_range
from .source_selection import quarter_from_filename as source_quarter_from_filename

CATALOG = standardization.column_catalog()
ALIASES = CATALOG.aliases
T100_LOGICAL_COLUMNS = CATALOG.t100_logical_columns
DB1B_LOGICAL_COLUMNS = CATALOG.db1b_logical_columns


def _wanted_columns(logical_columns: set[str]) -> set[str]:
    return set(CATALOG.wanted_columns(logical_columns))


T100_COLUMNS = CATALOG.t100_columns
DB1B_COLUMNS = CATALOG.db1b_columns


def quarter_from_filename(path: Path) -> pd.Period | None:
    return source_quarter_from_filename(path)


def files_for_quarter_range(
    inputs: Sequence[str],
    *,
    kind: str,
    start: str | None,
    end: str | None,
) -> list[Path]:
    return select_files_for_quarter_range(inputs, kind=kind, start=start, end=end)


def choose_column(frame: pd.DataFrame, logical_name: str, *, required: bool = False) -> str | None:
    return standardization.choose_column(frame, logical_name, required=required, catalog=CATALOG)


def make_quarter(frame: pd.DataFrame, source: Path) -> pd.Series:
    return standardization.make_quarter(frame, source, CATALOG)


def canonical_market(origin: pd.Series, destination: pd.Series) -> pd.DataFrame:
    return standardization.canonical_market(origin, destination)


def numeric(frame: pd.DataFrame, logical_name: str, default: float = 0) -> pd.Series:
    return standardization.numeric(frame, logical_name, default, CATALOG)


def standardize_t100(frame: pd.DataFrame, source: Path) -> pd.DataFrame:
    return standardization.standardize_t100(frame, source, CATALOG)


def standardize_db1b(frame: pd.DataFrame, source: Path) -> pd.DataFrame:
    return standardization.standardize_db1b(frame, source, CATALOG)


def _read_kind(path: Path, kind: str) -> Iterable[pd.DataFrame]:
    service = source_service.SourceReadService(
        read_chunks=read_table_chunks,
        t100_columns=T100_COLUMNS,
        db1b_columns=DB1B_COLUMNS,
        standardize_t100=standardize_t100,
        standardize_db1b=standardize_db1b,
    )
    return service.read_kind(path, kind)


def load_standardized(inputs: Sequence[str], kind: str) -> pd.DataFrame:
    if kind not in {"t100", "db1b"}:
        raise ValueError("kind must be 't100' or 'db1b'.")
    pieces = [
        frame for path in discover_files(inputs, label=kind) for frame in _read_kind(path, kind)
    ]
    if not pieces:
        raise ValueError(f"No usable {kind} records found.")
    return pd.concat(pieces, ignore_index=True)


def filter_quarters(frame: pd.DataFrame, start: str | None, end: str | None) -> pd.DataFrame:
    return source_service.filter_quarters(frame, start, end)


def aggregate_t100(t100: pd.DataFrame) -> pd.DataFrame:
    return aggregation.aggregate_t100(t100)


def _t100_parquet_columns() -> list[str]:
    return [name for name in T100_SCHEMA.names if normalize_column_name(name) in T100_COLUMNS]


def _t100_year_pieces(
    folder: Path, year: str, start: str | None, end: str | None
) -> tuple[list[pd.DataFrame], int]:
    def read_year(path: Path, kind: str) -> Iterable[pd.DataFrame]:
        raw = read_t100(folder, [year], columns=_t100_parquet_columns())
        yield standardize_t100(raw, path)

    return source_service.t100_source_pieces(
        folder / f"{year}.parquet", start, end, read_kind=read_year, aggregate=aggregate_t100
    )


def load_t100_aggregated(
    inputs: Sequence[str],
    start: str | None,
    end: str | None,
) -> tuple[pd.DataFrame, int]:
    pieces: list[pd.DataFrame] = []
    row_count = 0
    for value in inputs:
        folder = Path(value).expanduser()
        for year in t100_years_in_range(folder, start, end):
            source_pieces, source_rows = _t100_year_pieces(folder, year, start, end)
            pieces.extend(source_pieces)
            row_count += source_rows
    if not pieces:
        raise ValueError("No usable T-100 records found in the requested period.")
    return aggregation.combine_t100_pieces(pieces), row_count


def _db1b_parquet_columns() -> list[str]:
    return [name for name in DB1B_SCHEMA.names if normalize_column_name(name) in DB1B_COLUMNS]


def _db1b_period_pieces(
    folder: Path, period: str, start: str | None, end: str | None, fare_min: float, fare_max: float
) -> tuple[list[pd.DataFrame], int]:
    def read_period(path: Path, kind: str) -> Iterable[pd.DataFrame]:
        raw = read_db1b(folder, [period], columns=_db1b_parquet_columns())
        yield standardize_db1b(raw, path)

    return source_service.db1b_source_pieces(
        folder / f"{period}.parquet",
        start,
        end,
        fare_min,
        fare_max,
        read_kind=read_period,
        aggregate_chunk=aggregation.aggregate_db1b_chunk,
    )


def load_db1b_aggregated(
    inputs: Sequence[str],
    start: str | None,
    end: str | None,
    fare_min: float,
    fare_max: float,
) -> tuple[pd.DataFrame, int]:
    pieces: list[pd.DataFrame] = []
    row_count = 0
    for value in inputs:
        folder = Path(value).expanduser()
        for period in db1b_periods_in_range(folder, start, end):
            source_pieces, source_rows = _db1b_period_pieces(
                folder, period, start, end, fare_min, fare_max
            )
            pieces.extend(source_pieces)
            row_count += source_rows
    if not pieces:
        raise ValueError("No usable DB1B fare records found in the requested period.")
    return aggregation.combine_db1b_pieces(pieces), row_count


def aggregate_db1b(db1b: pd.DataFrame, fare_min: float, fare_max: float) -> pd.DataFrame:
    return aggregation.aggregate_db1b(db1b, fare_min, fare_max)
