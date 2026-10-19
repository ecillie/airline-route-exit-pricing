"""Injected orchestration for airport-location collection."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, runtime_checkable

import pandas as pd

from .domain import AirportLocationOptions


@runtime_checkable
class DownloadAirportMaster(Protocol):
    def __call__(self, destination: Path, *, refresh: bool = False) -> str: ...


@runtime_checkable
class CollectAirports(Protocol):
    def __call__(
        self, files: Sequence[Path], *, chunksize: int
    ) -> tuple[pd.DataFrame, int]: ...


@runtime_checkable
class BuildAirportDimension(Protocol):
    def __call__(
        self, observed: pd.DataFrame, master: pd.DataFrame, /, *, retrieved_at: str
    ) -> pd.DataFrame: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class AirportDependencies:
    discover: Callable[[Sequence[Path]], list[Path]]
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
    files = dependencies.discover(options.inputs)
    dependencies.report_discovery(len(files))
    master_action = dependencies.download_master(
        options.master_cache, refresh=options.refresh_master
    )
    dependencies.report_master(master_action, options.master_cache)
    observed, rows_scanned = dependencies.collect(files, chunksize=options.chunksize)
    master = dependencies.load_master(options.master_cache)
    master_mtime = dependencies.source_mtime(options.master_cache)
    retrieved_at = datetime.fromtimestamp(master_mtime, tz=UTC).isoformat()
    airports = dependencies.build_dimension(observed, master, retrieved_at=retrieved_at)
    return airports, len(files), rows_scanned, master_action
