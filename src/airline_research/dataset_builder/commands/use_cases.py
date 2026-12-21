"""Execute the dataset-builder module commands with injected computation."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .domain import (
    ExitMatchOptions,
    FinalBuildOptions,
    FlightBuildOptions,
)

type BuildFlights = Callable[[str | Path], pd.DataFrame]


type BuildFinalPanel = Callable[[str | Path, str | Path], pd.DataFrame]


type ReadWorkbook = Callable[[Path], pd.DataFrame]


type MatchExits = Callable[[pd.DataFrame], pd.DataFrame]


@dataclass(slots=True, frozen=True)
class FlightBuildDependencies:
    build: BuildFlights


@dataclass(slots=True, frozen=True)
class FinalBuildDependencies:
    build: BuildFinalPanel


@dataclass(slots=True, frozen=True)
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
