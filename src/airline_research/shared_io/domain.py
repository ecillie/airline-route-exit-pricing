"""Immutable options for public-data readers."""

from dataclasses import dataclass


@dataclass(slots=True, kw_only=True, frozen=True)
class TableReaderOptions:
    supported_suffixes: tuple[str, ...] = (".csv", ".csv.gz", ".zip", ".parquet")
    chunksize: int = 250_000
