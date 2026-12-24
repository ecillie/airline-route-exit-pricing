"""Write the route-exit events found in the cleaned route_exits tables."""

import json
import os
import shutil
from pathlib import Path
from typing import TypedDict

from ...util.parquet_tables import read_table, write_table
from ...util.paths import cleaned_dir, models_dir
from .detection import identify_exit_episodes
from .domain import CarrierLevel

_TOPIC = "route_exits"
_CLEANING_COMMAND = "uv run python -m airline_research.cleaning.run_all --only route_exits"


class ExitRunSettings(TypedDict):
    carrier_level: CarrierLevel
    min_absence_months: int
    min_active_months_before_exit: int
    min_performed_flights_before_exit: float
    require_competing_airline_at_exit: bool


def read_exit_settings(events_path: Path) -> ExitRunSettings:
    """Return the settings of the run that wrote the events table at ``events_path``."""
    stored = json.loads(_settings_path(events_path).read_text(encoding="utf-8"))
    return ExitRunSettings(**{**stored, "carrier_level": CarrierLevel(stored["carrier_level"])})


def _settings_path(events_path: Path) -> Path:
    return events_path.with_suffix(".settings.json")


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
    ``models_dir()``. The settings of the run are written beside the table, where
    ``read_exit_settings`` reads them. A missing cleaned table raises ``FileNotFoundError``
    and a threshold out of range raises ``ValueError``; neither writes anything.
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
    settings = ExitRunSettings(
        carrier_level=carrier_level,
        min_absence_months=min_absence_months,
        min_active_months_before_exit=min_active_months_before_exit,
        min_performed_flights_before_exit=min_performed_flights_before_exit,
        require_competing_airline_at_exit=require_competing_airline_at_exit,
    )
    settings_path = _settings_path(destination / _TOPIC / f"{name}.parquet")
    staged = settings_path.with_name(f".{settings_path.name}.tmp")
    previous = settings_path.with_name(f".{settings_path.name}.bak")
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    # The settings move into place before the table, and are put back if the table fails.
    try:
        staged.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        had_settings = settings_path.exists()
        if had_settings:
            shutil.copyfile(settings_path, previous)
        os.replace(staged, settings_path)
        try:
            table_path = write_table(events, _TOPIC, name, base_dir=destination)
        except BaseException:
            if had_settings:
                os.replace(previous, settings_path)
            else:
                settings_path.unlink()
            raise
    finally:
        staged.unlink(missing_ok=True)
        previous.unlink(missing_ok=True)
    return {name: table_path}
