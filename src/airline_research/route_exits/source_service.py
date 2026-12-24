"""Read and prepare monthly marketing-carrier sources."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

type MarketingStandardizer = Callable[..., pd.DataFrame]


@dataclass(slots=True, frozen=True)
class MarketingSourceOptions:
    directional: bool
    start: pd.Period | None
    end: pd.Period | None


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
