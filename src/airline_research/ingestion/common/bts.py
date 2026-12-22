"""Shared helpers for discovering, reading, and downloading BTS data files."""

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import BinaryIO

import pandas as pd
import requests

from ...util.shared_io.domain import TableReaderOptions
from ...util.shared_io.services import (
    discover_source_files,
    read_csv_chunks,
    read_source_table_chunks,
    selected_actual_columns,
)
from ...util.shared_io.transport import (
    WEBFORM_STATE_FIELDS as WEBFORM_STATE_FIELDS,
)
from ...util.shared_io.transport import (
    TransportDependencies,
    extract_webform_state,
    stream_zip_response,
    valid_zip_archive,
)
from ...util.shared_io.util import normalize_bts_column_name

SUPPORTED_SUFFIXES = TableReaderOptions().supported_suffixes
DEFAULT_CHUNK_SIZE = TableReaderOptions().chunksize


def normalize_column_name(column: object) -> str:
    return normalize_bts_column_name(column)


def normalize_columns(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result.columns = [normalize_column_name(column) for column in result.columns]
    return result


def clean_code(values: pd.Series) -> pd.Series:
    return values.astype("string").str.strip().str.upper()


def canonical_airport_pair(
    origin: pd.Series, destination: pd.Series, *, directional: bool = False
) -> tuple[pd.Series, pd.Series, pd.Series]:
    origin = clean_code(origin)
    destination = clean_code(destination)
    if directional:
        return origin, destination, origin + "->" + destination
    forward = origin <= destination
    airport_1 = origin.where(forward, destination)
    airport_2 = destination.where(forward, origin)
    return airport_1, airport_2, airport_1 + "-" + airport_2


def discover_files(inputs: Sequence[str | Path], *, label: str = "input") -> list[Path]:
    from ...gathering.source_adapter import gathering_source_store

    return discover_source_files(
        inputs,
        label=label,
        store=gathering_source_store(),
        options=TableReaderOptions(),
    )


def _selected_actual_columns(
    columns: Iterable[object], wanted_columns: set[str] | None
) -> list[object] | None:
    return selected_actual_columns(columns, wanted_columns)


def _read_csv_chunks(
    stream_or_path: str | Path | BinaryIO,
    *,
    wanted_columns: set[str] | None,
    chunksize: int,
) -> Iterable[pd.DataFrame]:
    yield from read_csv_chunks(
        stream_or_path,
        wanted_columns=wanted_columns,
        chunksize=chunksize,
    )


def read_table_chunks(
    path: Path,
    *,
    wanted_columns: set[str] | None = None,
    chunksize: int = DEFAULT_CHUNK_SIZE,
) -> Iterable[pd.DataFrame]:
    from ...gathering.source_adapter import gathering_source_store

    yield from read_source_table_chunks(
        path,
        wanted_columns=wanted_columns,
        chunksize=chunksize,
        store=gathering_source_store(),
    )


def valid_zip(path: Path) -> bool:
    return valid_zip_archive(path)


def webform_state(page: str, *, form_name: str = "BTS form") -> dict[str, str]:
    return extract_webform_state(
        page,
        form_name=form_name,
        field_names=WEBFORM_STATE_FIELDS,
    )


def stream_response_to_zip(response: requests.Response, destination: Path) -> None:
    from ...gathering.cache import guard_download

    stream_zip_response(
        response,
        destination,
        TransportDependencies(guard_download=guard_download, valid_zip=valid_zip),
    )
