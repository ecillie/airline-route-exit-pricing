"""Configuration values for the quarterly ULCC-exit pipeline."""

from dataclasses import dataclass

ULCC_DEFAULT = ("F9", "NK", "G4")


@dataclass(slots=True, frozen=True)
class ExitRules:
    min_pre_quarters: "int"
    min_post_quarters: "int"
    min_pre_departures: "float"
    min_pre_active_quarters: "int"
    max_gap_quarters: "int"
    require_other_service_quarters: "int"
