"""Values for monthly route-exit analysis."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path

from ..cleaning.route_exits import (
    DEFAULT_DIRECTIONAL,
    DEFAULT_MIN_ACTIVE_DEPARTURES,
    DEFAULT_SERVICE_CLASSES,
)
from ..models.route_exits import CarrierLevel
from ..util.paths import outputs_dir


@dataclass(slots=True, frozen=True)
class MonthlyExitOptions:
    t100: tuple[str | Path, ...] = ("data/raw/t100",)
    carrier_level: CarrierLevel = CarrierLevel.MARKETING
    marketing_data: Path = Path("data/raw/on_time")
    download_marketing_data: bool = False
    output: Path = field(default_factory=lambda: outputs_dir() / "airline_route_exits.txt")
    excel_output: Path = field(
        default_factory=lambda: outputs_dir() / "route_exit_summary_tables.xlsx"
    )
    min_absence_months: int = 12
    min_active_departures: float = DEFAULT_MIN_ACTIVE_DEPARTURES
    min_active_months_before_exit: int = 12
    min_performed_flights_before_exit: float = 10
    require_competing_airline_at_exit: bool = False
    service_classes: tuple[str, ...] = DEFAULT_SERVICE_CLASSES
    all_service_classes: bool = False
    directional: bool = DEFAULT_DIRECTIONAL
    start_month: str | None = None
    end_month: str | None = None


def options_from_namespace(args: argparse.Namespace) -> MonthlyExitOptions:
    return MonthlyExitOptions(
        t100=tuple(args.t100),
        carrier_level=CarrierLevel(args.carrier_level),
        marketing_data=args.marketing_data,
        download_marketing_data=args.download_marketing_data,
        output=args.output,
        excel_output=args.excel_output,
        min_absence_months=args.min_absence_months,
        min_active_departures=args.min_active_departures,
        min_active_months_before_exit=args.min_active_months_before_exit,
        min_performed_flights_before_exit=args.min_performed_flights_before_exit,
        require_competing_airline_at_exit=args.require_competing_airline_at_exit,
        service_classes=tuple(args.service_classes),
        all_service_classes=args.all_service_classes,
        directional=args.directional,
        start_month=args.start_month,
        end_month=args.end_month,
    )
