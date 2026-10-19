"""Execute the dataset-builder module commands with injected computation."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

import pandas as pd

from .domain import (
    ExitMatchOptions,
    FinalBuildOptions,
    FlightBuildOptions,
)


@runtime_checkable
class BuildFlights(Protocol):
    def __call__(self, raw_data_dir: str | Path) -> pd.DataFrame: ...


@runtime_checkable
class BuildFinalPanel(Protocol):
    def __call__(
        self,
        output_path: str | Path,
        diagnostics_dir: str | Path,
    ) -> pd.DataFrame: ...


@runtime_checkable
class ReadWorkbook(Protocol):
    def __call__(self, path: Path) -> pd.DataFrame: ...


@runtime_checkable
class MatchExits(Protocol):
    def __call__(self, flights: pd.DataFrame) -> pd.DataFrame: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class FlightBuildDependencies:
    build: BuildFlights


@dataclass(slots=True, kw_only=True, frozen=True)
class FinalBuildDependencies:
    build: BuildFinalPanel


@dataclass(slots=True, kw_only=True, frozen=True)
class ExitMatchDependencies:
    read_workbook: ReadWorkbook
    match: MatchExits


def run_flight_build(
    options: FlightBuildOptions,
    dependencies: FlightBuildDependencies,
) -> pd.DataFrame:
    flights = dependencies.build(options.raw_data_dir)
    options.output_path.parent.mkdir(parents=True, exist_ok=True)
    flights.to_excel(options.output_path, index=False)
    return flights


def run_final_build(
    options: FinalBuildOptions,
    dependencies: FinalBuildDependencies,
) -> pd.DataFrame:
    return dependencies.build(options.output_path, options.diagnostics_dir)


def run_exit_match(
    options: ExitMatchOptions,
    dependencies: ExitMatchDependencies,
) -> pd.DataFrame:
    flights = dependencies.read_workbook(options.input_path)
    matched = dependencies.match(flights)
    options.output_path.parent.mkdir(parents=True, exist_ok=True)
    matched.to_excel(options.output_path, index=False)
    return matched
