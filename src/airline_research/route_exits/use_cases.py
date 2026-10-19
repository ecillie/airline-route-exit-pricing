"""Shared monthly route-exit orchestration."""

import pandas as pd

from .analysis import identify_exit_episodes
from .data import (
    load_marketing_monthly_routes_with_options,
    load_monthly_routes_with_options,
)
from .domain import CarrierLevel, MonthlyExitOptions
from .download import ensure_marketing_data_with_options
from .policy import MonthlyExitPolicy


def load_monthly_exit_data(
    options: MonthlyExitOptions,
) -> tuple[pd.DataFrame, pd.DataFrame | None, int]:
    if options.carrier_level is CarrierLevel.MARKETING:
        if options.download_marketing_data:
            ensure_marketing_data_with_options(options)
        monthly, operator_detail, rows_read = (
            load_marketing_monthly_routes_with_options(options)
        )
        return monthly, operator_detail, rows_read
    monthly, rows_read = load_monthly_routes_with_options(options)
    return monthly, None, rows_read


def run_monthly_exit_analysis(options: MonthlyExitOptions) -> tuple[pd.DataFrame, int]:
    if violation := MonthlyExitPolicy(options=options).find_violation():
        raise violation
    monthly, operator_detail, rows_read = load_monthly_exit_data(options)
    events = identify_exit_episodes(
        monthly,
        min_absence_months=options.min_absence_months,
        min_active_months_before_exit=options.min_active_months_before_exit,
        min_performed_flights_before_exit=options.min_performed_flights_before_exit,
        require_competing_airline_at_exit=options.require_competing_airline_at_exit,
        operator_detail=operator_detail,
    )
    return events, rows_read
