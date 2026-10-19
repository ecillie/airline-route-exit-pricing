"""Compatibility entry point for monthly airline route-exit detection."""

import pandas as pd

from . import episode_detection

EVENT_COLUMNS = episode_detection.EVENT_COLUMNS


def identify_exit_episodes(
    monthly: pd.DataFrame,
    *,
    min_absence_months: int,
    min_active_months_before_exit: int,
    min_performed_flights_before_exit: float = 0,
    require_competing_airline_at_exit: bool = False,
    operator_detail: pd.DataFrame | None = None,
) -> pd.DataFrame:
    return episode_detection.identify_exit_episodes(
        monthly,
        min_absence_months=min_absence_months,
        min_active_months_before_exit=min_active_months_before_exit,
        min_performed_flights_before_exit=min_performed_flights_before_exit,
        require_competing_airline_at_exit=require_competing_airline_at_exit,
        operator_detail=operator_detail,
    )
