"""Execute the dataset-builder module commands with injected computation."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .domain import FinalBuildOptions

type BuildFinalPanel = Callable[[str | Path, str | Path], pd.DataFrame]


@dataclass(slots=True, frozen=True)
class FinalBuildDependencies:
    build: BuildFinalPanel


def run_final_build(
    options: FinalBuildOptions,
    dependencies: FinalBuildDependencies,
) -> pd.DataFrame:
    return dependencies.build(options.output_path, options.diagnostics_dir)
