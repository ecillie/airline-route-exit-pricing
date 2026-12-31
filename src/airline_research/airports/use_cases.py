"""Injected orchestration for airport-location collection."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .domain import AirportLocationOptions
from .source_service import AirportSource

type CollectAirports = Callable[..., tuple[pd.DataFrame, int]]


type BuildAirportDimension = Callable[..., pd.DataFrame]


@dataclass(slots=True, frozen=True)
class AirportDependencies:
    discover: Callable[[Sequence[Path]], list[AirportSource]]
    collect: CollectAirports
    load_master: Callable[[Path], pd.DataFrame]
    retrieved_at: Callable[[Path], str]
    build_dimension: BuildAirportDimension
    report_discovery: Callable[[int], None]


def run_airport_location_analysis(
    options: AirportLocationOptions, folder: Path, dependencies: AirportDependencies
) -> tuple[pd.DataFrame, int, int]:
    """Read the fetched ``folder``, which holds the folders ``t100``, ``db1b`` and ``airports``."""
    sources = dependencies.discover((folder / "t100", folder / "db1b"))
    period_count = sum(len(source.periods) for source in sources)
    dependencies.report_discovery(period_count)
    observed, rows_scanned = dependencies.collect(sources, chunksize=options.chunksize)
    master = dependencies.load_master(folder / "airports")
    retrieved_at = dependencies.retrieved_at(folder / "airports")
    airports = dependencies.build_dimension(observed, master, retrieved_at=retrieved_at)
    return airports, period_count, rows_scanned
