"""Read and prepare monthly T-100 and marketing-carrier sources."""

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


@runtime_checkable
class T100Standardizer(Protocol):
    def __call__(
        self,
        frame: pd.DataFrame,
        /,
        *,
        directional: bool,
        service_classes: set[str] | None,
        start_month: pd.Period | None,
        end_month: pd.Period | None,
    ) -> pd.DataFrame: ...


@runtime_checkable
class MarketingStandardizer(Protocol):
    def __call__(
        self,
        frame: pd.DataFrame,
        /,
        *,
        directional: bool,
        start: pd.Period | None,
        end: pd.Period | None,
    ) -> pd.DataFrame: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class SourceReadService:
    read_chunks: ChunkReader
    normalize_columns: Callable[[pd.DataFrame], pd.DataFrame]
    select_t100_columns: Callable[[Iterable[object]], list[str]]
    resolve_marketing_columns: Callable[[pd.DataFrame], pd.DataFrame]
    t100_columns: frozenset[str]
    marketing_columns: frozenset[str]

    def read_t100(self, path: Path) -> Iterable[pd.DataFrame]:
        for frame in self.read_chunks(path, wanted_columns=set(self.t100_columns)):
            frame = self.normalize_columns(frame)
            columns = self.select_t100_columns(frame.columns)
            yield frame[columns]

    def read_marketing(self, path: Path) -> Iterable[pd.DataFrame]:
        for frame in self.read_chunks(path, wanted_columns=set(self.marketing_columns)):
            yield self.resolve_marketing_columns(frame)


@dataclass(slots=True, kw_only=True, frozen=True)
class T100SourceOptions:
    directional: bool
    service_classes: frozenset[str] | None
    start: pd.Period | None
    end: pd.Period | None


@dataclass(slots=True, kw_only=True, frozen=True)
class MarketingSourceOptions:
    directional: bool
    start: pd.Period | None
    end: pd.Period | None


def prepare_t100_source(
    path: Path,
    options: T100SourceOptions,
    *,
    read_file: Callable[[Path], Iterable[pd.DataFrame]],
    standardize: T100Standardizer,
    aggregate: Callable[[pd.DataFrame], pd.DataFrame],
) -> tuple[list[pd.DataFrame], int]:
    pieces: list[pd.DataFrame] = []
    rows_read = 0
    service_classes = (
        set(options.service_classes) if options.service_classes is not None else None
    )
    for raw in read_file(path):
        rows_read += len(raw)
        clean = standardize(
            raw,
            directional=options.directional,
            service_classes=service_classes,
            start_month=options.start,
            end_month=options.end,
        )
        if clean.empty is False:
            pieces.append(aggregate(clean))
    return pieces, rows_read


def prepare_marketing_source(
    path: Path,
    options: MarketingSourceOptions,
    *,
    read_file: Callable[[Path], Iterable[pd.DataFrame]],
    standardize: MarketingStandardizer,
    aggregate: Callable[[pd.DataFrame], pd.DataFrame],
) -> tuple[list[pd.DataFrame], int]:
    pieces: list[pd.DataFrame] = []
    rows_read = 0
    for raw in read_file(path):
        rows_read += len(raw)
        clean = standardize(
            raw, directional=options.directional, start=options.start, end=options.end
        )
        if clean.empty is False:
            pieces.append(aggregate(clean))
    return pieces, rows_read
