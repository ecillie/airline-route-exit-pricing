"""Paths for the three dataset-builder module commands."""

from dataclasses import dataclass, field
from pathlib import Path

from ...paths import default_project_root

PROJECT_ROOT = Path(__file__).absolute().parents[4]


def default_raw_data_dir() -> Path:
    return default_project_root().joinpath("data", "raw")


def default_combined_output_path() -> Path:
    return default_project_root().joinpath("output", "combined_flight_data.xlsx")


def default_score_path() -> Path:
    return default_project_root().joinpath(
        "output", "business_model_spectrum", "spectrum_summary.csv"
    )


def default_final_output_path() -> Path:
    return default_project_root().joinpath("output", "initial_flights.xlsx")


def default_diagnostics_dir() -> Path:
    return default_project_root().joinpath("output", "dataset_builder")


def default_exit_output_path() -> Path:
    return default_project_root().joinpath("output", "flights_with_exits.xlsx")


@dataclass(slots=True, kw_only=True, frozen=True)
class FlightBuildOptions:
    raw_data_dir: Path = field(default_factory=default_raw_data_dir)
    output_path: Path = field(default_factory=default_combined_output_path)


@dataclass(slots=True, kw_only=True, frozen=True)
class FinalBuildOptions:
    raw_data_dir: Path = field(default_factory=default_raw_data_dir)
    score_path: Path = field(default_factory=default_score_path)
    output_path: Path = field(default_factory=default_final_output_path)
    diagnostics_dir: Path = field(default_factory=default_diagnostics_dir)


@dataclass(slots=True, kw_only=True, frozen=True)
class ExitMatchOptions:
    raw_data_dir: Path = field(default_factory=default_raw_data_dir)
    input_path: Path = field(default_factory=default_combined_output_path)
    output_path: Path = field(default_factory=default_exit_output_path)
