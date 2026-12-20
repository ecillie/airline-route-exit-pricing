"""Inputs for the thesis adaptation on a fixed selected sample."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class ThesisAdaptationOptions:
    input_dir: Path
    followup_dir: Path
    risk_set_dir: Path
    output_dir: Path
