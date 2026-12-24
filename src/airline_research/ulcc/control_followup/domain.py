"""Options for the prospective control follow-up analysis."""

from dataclasses import dataclass
from pathlib import Path

from ...models.ulcc.followup import CensorMode, FollowupSettings


@dataclass(slots=True, frozen=True)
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

    @property
    def followup_settings(self) -> FollowupSettings:
        return FollowupSettings(
            distance_penalty=self.distance_penalty,
            concentration_penalty=self.concentration_penalty,
            running_penalty=self.running_penalty,
            candidate_count=self.candidate_count,
            control_count=self.control_count,
            sequential_calibration=self.sequential_calibration,
            censor_after_inactive_quarters=self.censor_after_inactive_quarters,
            censor_mode=self.censor_mode,
        )
