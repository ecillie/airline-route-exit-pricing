"""Paths for the dataset-builder module commands."""

from dataclasses import dataclass, field
from pathlib import Path

from ...models.flight_panel.carrier_type import default_score_path
from ...util.paths import default_project_root, outputs_dir

PROJECT_ROOT = Path(__file__).absolute().parents[4]


def default_raw_data_dir() -> Path:
    return default_project_root().joinpath("data", "raw")


def default_combined_output_path() -> Path:
    return outputs_dir() / "combined_flight_data.xlsx"


def default_final_output_path() -> Path:
    return outputs_dir() / "initial_flights.xlsx"


def default_diagnostics_dir() -> Path:
    return outputs_dir() / "dataset_builder"


@dataclass(slots=True, frozen=True)
class FlightBuildOptions:
    raw_data_dir: Path = field(default_factory=default_raw_data_dir)
    output_path: Path = field(default_factory=default_combined_output_path)


@dataclass(slots=True, frozen=True)
class FinalBuildOptions:
    raw_data_dir: Path = field(default_factory=default_raw_data_dir)
    score_path: Path = field(default_factory=default_score_path)
    output_path: Path = field(default_factory=default_final_output_path)
    diagnostics_dir: Path = field(default_factory=default_diagnostics_dir)
