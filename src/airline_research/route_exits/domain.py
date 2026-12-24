"""Values for monthly route-exit analysis."""

import argparse
from dataclasses import dataclass
from enum import StrEnum, auto
from pathlib import Path
from typing import cast

import pandas as pd

from ..cleaning.route_exits import (
    DEFAULT_DIRECTIONAL,
    DEFAULT_MIN_ACTIVE_DEPARTURES,
    DEFAULT_SERVICE_CLASSES,
)


class CarrierLevel(StrEnum):
    MARKETING = auto()
    OPERATOR = auto()


@dataclass(slots=True, frozen=True)
class MonthlyExitOptions:
    t100: tuple[str | Path, ...] = ("data/raw/t100",)
    carrier_level: CarrierLevel = CarrierLevel.MARKETING
    marketing_data: Path = Path("data/raw/on_time")
    download_marketing_data: bool = False
    output: Path = Path("output/airline_route_exits.txt")
    excel_output: Path = Path("output/route_exit_summary_tables.xlsx")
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


@dataclass(slots=True, frozen=True)
class EpisodeWindow:
    last_service: pd.Period
    return_month: pd.Period | None
    observation_end: pd.Period

    @property
    def exit_month(self) -> pd.Period:
        return self.last_service + 1

    @property
    def absence_end(self) -> pd.Period:
        return (
            cast(pd.Period, self.return_month - 1)
            if self.return_month is not None
            else self.observation_end
        )

    @property
    def absence_months(self) -> int:
        return int(self.absence_end.ordinal - self.exit_month.ordinal + 1)

    @property
    def lookback_start(self) -> pd.Period:
        return cast(pd.Period, self.last_service - 11)


@dataclass(slots=True, frozen=True)
class ContinuingService:
    months: int
    through: pd.Period | None
    status: str
    summary: str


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
