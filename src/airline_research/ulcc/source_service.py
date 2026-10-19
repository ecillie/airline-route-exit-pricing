"""Source reading and per-file preparation for ULCC inputs."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

import pandas as pd


@runtime_checkable
class ChunkReader(Protocol):
    def __call__(
        self, path: Path, *, wanted_columns: set[str]
    ) -> Iterable[pd.DataFrame]: ...


def filter_quarters(
    frame: pd.DataFrame, start: str | None, end: str | None
) -> pd.DataFrame:
    keep = pd.Series(True, index=frame.index)
    if start:
        keep &= frame["quarter"] >= pd.Period(start, freq="Q")
    if end:
        keep &= frame["quarter"] <= pd.Period(end, freq="Q")
    return frame.loc[keep].copy()


@dataclass(slots=True, kw_only=True, frozen=True)
class SourceReadService:
    read_chunks: ChunkReader
    t100_columns: frozenset[str]
    db1b_columns: frozenset[str]
    standardize_t100: Callable[[pd.DataFrame, Path], pd.DataFrame]
    standardize_db1b: Callable[[pd.DataFrame, Path], pd.DataFrame]

    def read_kind(self, path: Path, kind: str) -> Iterable[pd.DataFrame]:
        columns = self.t100_columns if kind == "t100" else self.db1b_columns
        standardizer = (
            self.standardize_t100 if kind == "t100" else self.standardize_db1b
        )
        for raw_frame in self.read_chunks(path, wanted_columns=set(columns)):
            yield standardizer(raw_frame, path)


def t100_source_pieces(
    path: Path,
    start: str | None,
    end: str | None,
    *,
    read_kind: Callable[[Path, str], Iterable[pd.DataFrame]],
    aggregate: Callable[[pd.DataFrame], pd.DataFrame],
) -> tuple[list[pd.DataFrame], int]:
    pieces: list[pd.DataFrame] = []
    row_count = 0
    for standardized in read_kind(path, "t100"):
        standardized = filter_quarters(standardized, start, end)
        row_count += len(standardized)
        if not standardized.empty:
            pieces.append(aggregate(standardized))
    return pieces, row_count


def db1b_source_pieces(
    path: Path,
    start: str | None,
    end: str | None,
    fare_min: float,
    fare_max: float,
    *,
    read_kind: Callable[[Path, str], Iterable[pd.DataFrame]],
    aggregate_chunk: Callable[[pd.DataFrame, float, float], pd.DataFrame | None],
) -> tuple[list[pd.DataFrame], int]:
    pieces: list[pd.DataFrame] = []
    row_count = 0
    for standardized in read_kind(path, "db1b"):
        standardized = filter_quarters(standardized, start, end)
        row_count += len(standardized)
        part = aggregate_chunk(standardized, fare_min, fare_max)
        if part is not None:
            pieces.append(part)
    return pieces, row_count
