"""Read and prepare monthly T-100 and marketing-carrier sources."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

type T100Standardizer = Callable[..., pd.DataFrame]
type MarketingStandardizer = Callable[..., pd.DataFrame]


@dataclass(slots=True, frozen=True)
class SourceReadService:
    normalize_columns: Callable[[pd.DataFrame], pd.DataFrame]
    select_t100_columns: Callable[[Iterable[object]], list[str]]
    resolve_marketing_columns: Callable[[pd.DataFrame], pd.DataFrame]

    def read_t100(self, frame: pd.DataFrame) -> pd.DataFrame:
        frame = self.normalize_columns(frame)
        return frame[self.select_t100_columns(frame.columns)]

    def read_marketing(self, frame: pd.DataFrame) -> pd.DataFrame:
        return self.resolve_marketing_columns(frame)


@dataclass(slots=True, frozen=True)
class T100SourceOptions:
    directional: bool
    service_classes: frozenset[str] | None
    start: pd.Period | None
    end: pd.Period | None


@dataclass(slots=True, frozen=True)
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
    service_classes = set(options.service_classes) if options.service_classes is not None else None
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
