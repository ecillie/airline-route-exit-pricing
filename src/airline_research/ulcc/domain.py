"""Values for the quarterly ULCC-exit command."""

import argparse
from dataclasses import dataclass
from pathlib import Path

from .config import ULCC_DEFAULT, ExitRules


@dataclass(slots=True, kw_only=True, frozen=True)
class QuarterlyExitOptions:
    t100: tuple[str, ...] = ("data/raw/t100",)
    db1b: tuple[str, ...] = ("data/raw/db1b",)
    download: bool = False
    output_dir: Path = Path("output/expanded_dataset")
    ulcc: tuple[str, ...] = ULCC_DEFAULT
    start_quarter: str | None = None
    end_quarter: str | None = None
    min_pre_quarters: int = 4
    min_post_quarters: int = 5
    min_pre_active_quarters: int = 4
    min_pre_departures: float = 12
    max_gap_quarters: int = 0
    require_other_service_quarters: int = 5
    fare_min: float = 20
    fare_max: float = 5000

    @property
    def exit_rules(self) -> ExitRules:
        return ExitRules(
            min_pre_quarters=self.min_pre_quarters,
            min_post_quarters=self.min_post_quarters,
            min_pre_departures=self.min_pre_departures,
            min_pre_active_quarters=self.min_pre_active_quarters,
            max_gap_quarters=self.max_gap_quarters,
            require_other_service_quarters=self.require_other_service_quarters,
        )


def quarterly_options_from_namespace(args: argparse.Namespace) -> QuarterlyExitOptions:
    return QuarterlyExitOptions(
        t100=tuple(args.t100),
        db1b=tuple(args.db1b),
        download=args.download,
        output_dir=args.output_dir,
        ulcc=tuple(args.ulcc),
        start_quarter=args.start_quarter,
        end_quarter=args.end_quarter,
        min_pre_quarters=args.min_pre_quarters,
        min_post_quarters=args.min_post_quarters,
        min_pre_active_quarters=args.min_pre_active_quarters,
        min_pre_departures=args.min_pre_departures,
        max_gap_quarters=args.max_gap_quarters,
        require_other_service_quarters=args.require_other_service_quarters,
        fare_min=args.fare_min,
        fare_max=args.fare_max,
    )
