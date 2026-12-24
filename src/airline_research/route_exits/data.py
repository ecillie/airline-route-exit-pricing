"""Loaders for operator- and marketing-carrier monthly route data."""

import argparse
from pathlib import Path
from typing import cast

import pandas as pd

from ..cleaning.route_exits import (
    load_marketing_carrier_monthly_routes,
    load_operator_monthly_routes,
)
from .domain import MonthlyExitOptions


def _month_bound(value: str | None) -> pd.Period | None:
    return cast(pd.Period, pd.Period(value, freq="M")) if value else None


def first_nonempty(values: pd.Series):
    values = values.dropna()
    if values.empty:
        return pd.NA
    nonempty = values[values.astype(str).str.len() > 0]
    return nonempty.iloc[0] if len(nonempty) else pd.NA


def load_monthly_routes(args: argparse.Namespace) -> tuple[pd.DataFrame, int]:
    return load_monthly_routes_with_options(
        MonthlyExitOptions(
            t100=tuple(args.t100),
            all_service_classes=args.all_service_classes,
            service_classes=tuple(args.service_classes),
            directional=args.directional,
            start_month=args.start_month,
            end_month=args.end_month,
            min_active_departures=args.min_active_departures,
        )
    )


def load_monthly_routes_with_options(
    options: MonthlyExitOptions,
) -> tuple[pd.DataFrame, int]:
    return load_operator_monthly_routes(
        options.t100,
        start=_month_bound(options.start_month),
        end=_month_bound(options.end_month),
        service_classes=None if options.all_service_classes else options.service_classes,
        directional=options.directional,
        min_active_departures=options.min_active_departures,
    )


def load_marketing_monthly_routes(
    args: argparse.Namespace,
) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    return load_marketing_monthly_routes_with_options(
        MonthlyExitOptions(
            marketing_data=args.marketing_data,
            directional=args.directional,
            start_month=args.start_month,
            end_month=args.end_month,
            min_active_departures=args.min_active_departures,
        )
    )


def load_marketing_monthly_routes_with_options(
    options: MonthlyExitOptions,
) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    return load_marketing_carrier_monthly_routes(
        Path(options.marketing_data),
        start=_month_bound(options.start_month),
        end=_month_bound(options.end_month),
        directional=options.directional,
        min_active_departures=options.min_active_departures,
    )
