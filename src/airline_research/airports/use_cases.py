"""Injected orchestration for airport-location collection."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from .domain import AirportLocationOptions
from .source_service import AirportSource

type DownloadAirportMaster = Callable[..., str]


type CollectAirports = Callable[..., tuple[pd.DataFrame, int]]


type BuildAirportDimension = Callable[..., pd.DataFrame]


@dataclass(slots=True, frozen=True)
class AirportDependencies:
    discover: Callable[[Sequence[Path]], list[AirportSource]]
    download_master: DownloadAirportMaster
    collect: CollectAirports
    load_master: Callable[[Path], pd.DataFrame]
    source_mtime: Callable[[Path], float]
    build_dimension: BuildAirportDimension
    report_discovery: Callable[[int], None]
    report_master: Callable[[str, Path], None]


def run_airport_location_analysis(
    options: AirportLocationOptions, dependencies: AirportDependencies
) -> tuple[pd.DataFrame, int, int, str]:
    sources = dependencies.discover(options.inputs)
    period_count = sum(len(source.periods) for source in sources)
    dependencies.report_discovery(period_count)
    master_action = dependencies.download_master(
        options.master_cache, refresh=options.refresh_master
    )
    dependencies.report_master(master_action, options.master_cache)
    observed, rows_scanned = dependencies.collect(sources, chunksize=options.chunksize)
    master = dependencies.load_master(options.master_cache)
    master_mtime = dependencies.source_mtime(options.master_cache)
    retrieved_at = datetime.fromtimestamp(master_mtime, tz=UTC).isoformat()
    airports = dependencies.build_dimension(observed, master, retrieved_at=retrieved_at)
    return airports, period_count, rows_scanned, master_action
