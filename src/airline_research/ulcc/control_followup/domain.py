"""Options for the prospective control follow-up analysis."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class CensorMode(StrEnum):
    RENORMALIZED = "renormalized"
    COMPLETE_SET = "complete-set"


@dataclass(slots=True, kw_only=True, frozen=True)
class FollowupOptions:
    input_dir: Path
    risk_set_dir: Path
    output_dir: Path
    distance_penalty: float = 0.10
    concentration_penalty: float = 0.05
    running_penalty: float = 20.0
    candidate_count: int = 25
    control_count: int = 5
    sequential_calibration: bool = True
    censor_after_inactive_quarters: int = 1
    censor_mode: CensorMode = CensorMode.RENORMALIZED
