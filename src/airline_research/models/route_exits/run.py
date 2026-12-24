"""Write the route-exit events found in the cleaned route_exits tables."""

from pathlib import Path

from ...util.parquet_tables import read_table, write_table
from ...util.paths import cleaned_dir, models_dir
from .detection import identify_exit_episodes
from .domain import CarrierLevel

_TOPIC = "route_exits"
_CLEANING_COMMAND = "uv run python -m airline_research.cleaning.run_all --only route_exits"


def run_exit_model(
    *,
    carrier_level: CarrierLevel = CarrierLevel.MARKETING,
    min_absence_months: int = 12,
    min_active_months_before_exit: int = 12,
    min_performed_flights_before_exit: float = 10,
    require_competing_airline_at_exit: bool = False,
    cleaned_base_dir: Path | None = None,
    base_dir: Path | None = None,
) -> dict[str, Path]:
    """Write the exit events of one carrier level and return the table's path by name.

    The cleaned tables are read under ``cleaned_base_dir``, which defaults to
    ``cleaned_dir()``, and the events are written under ``base_dir``, which defaults to
    ``models_dir()``. A missing cleaned table raises ``FileNotFoundError`` and a threshold out
    of range raises ``ValueError``; neither writes anything.
    """
    carrier_level = CarrierLevel(carrier_level)
    if min_absence_months < 1:
        raise ValueError("min_absence_months must be at least 1.")
    if not 1 <= min_active_months_before_exit <= 12:
        raise ValueError("min_active_months_before_exit must be between 1 and 12.")
    if min_performed_flights_before_exit < 0:
        raise ValueError("min_performed_flights_before_exit cannot be negative.")

    marketing = carrier_level is CarrierLevel.MARKETING
    names = [f"{carrier_level}_monthly_routes"]
    if marketing:
        names.append("marketing_operator_detail")
    source = cleaned_dir() if cleaned_base_dir is None else cleaned_base_dir
    for name in names:
        path = source / _TOPIC / f"{name}.parquet"
        if not path.is_file():
            raise FileNotFoundError(
                f"Cleaned table {path} is missing; create it with `{_CLEANING_COMMAND}`."
            )
    tables = [read_table(_TOPIC, name, base_dir=source) for name in names]

    events = identify_exit_episodes(
        tables[0],
        min_absence_months=min_absence_months,
        min_active_months_before_exit=min_active_months_before_exit,
        min_performed_flights_before_exit=min_performed_flights_before_exit,
        require_competing_airline_at_exit=require_competing_airline_at_exit,
        operator_detail=tables[1] if marketing else None,
    )
    name = f"exit_events_{carrier_level}"
    destination = models_dir() if base_dir is None else base_dir
    return {name: write_table(events, _TOPIC, name, base_dir=destination)}
