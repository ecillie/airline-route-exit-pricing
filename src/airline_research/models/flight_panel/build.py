"""Build the research-ready flight, exit, and carrier-type panel as a Parquet table."""

import logging
from pathlib import Path

import pandas as pd

from ...cleaning.flights import flight_pipeline
from ...cleaning.on_time import on_time_folder
from ...util.parquet_tables import write_table
from ...util.paths import models_dir, outputs_dir
from .carrier_type import add_carrier_type, default_score_path
from .diagnostics import write_diagnostics
from .exits import exits_pipeline, match_flights_exit

EXIT_SOURCE_NOTE = (
    "Exits come from data/cleaned/route_exits, not from --raw-data-dir "
    "(refresh it with uv run airline-research clean --only route_exits)."
)
_QUARTER_COLUMNS = ("year_quarter", "year_quarter_exit", "year_quarter_return")

logger = logging.getLogger(__name__)


def build_flight_panel(
    raw_data_dir: str | Path | None = None,
    score_path: str | Path | None = None,
    output_path: str | Path | None = None,
    diagnostics_dir: str | Path | None = None,
    *,
    cleaned_base_dir: Path | None = None,
    base_dir: Path | None = None,
) -> dict[str, Path]:
    """Write the flight panel and its diagnostics, and return the written paths by name.

    The exit model is rerun with its default settings, reading under ``cleaned_base_dir`` and
    writing under ``base_dir``, which also holds the default ``score_path`` and
    ``output_path``. ``raw_data_dir`` applies to flights only. When it is given, On-Time is read
    from its ``on_time`` folder; without it, every published month is fetched from the shared
    volume and the other sources are read from ``raw_dir()``. ``diagnostics_dir`` defaults to
    ``outputs_dir() / "flight_panel"``. The quarter columns are text such as ``2023Q1``. An
    ``output_path`` that is not ``.parquet`` raises ``ValueError`` before anything is built.
    """
    models = models_dir() if base_dir is None else base_dir
    if score_path is None and base_dir is not None:
        score_path = base_dir / "business_model" / default_score_path().name
    output = (
        models / "flight_panel" / "flight_panel.parquet"
        if output_path is None
        else Path(output_path)
    )
    if output.suffix != ".parquet":
        raise ValueError(f"The flight panel is written as a Parquet table, not {output}")
    diagnostics = (
        outputs_dir() / "flight_panel" if diagnostics_dir is None else Path(diagnostics_dir)
    )

    given = None if raw_data_dir is None else Path(raw_data_dir) / "on_time"
    with on_time_folder(given) as on_time:
        flights = flight_pipeline(raw_data_dir, on_time_dir=on_time)
    logger.info("%s", EXIT_SOURCE_NOTE)
    exits = exits_pipeline(cleaned_base_dir=cleaned_base_dir, base_dir=base_dir)
    flights = match_flights_exit(flights, exits)
    flights = add_carrier_type(flights, score_path=score_path)
    flights = _storable(flights)
    written = write_diagnostics(flights, diagnostics)
    panel_path = write_table(
        flights, output.parent.name, output.stem, base_dir=output.parent.parent
    )
    return {"flight_panel": panel_path, **written}


def _storable(flights: pd.DataFrame) -> pd.DataFrame:
    """Return the panel with quarters as text and one kind of missing value per text column.

    Parquet holds one kind of null per column, and the joins leave both ``None`` and NaN.
    The exit table marks a blank with ``""``, which is stored as null too.
    """
    flights = flights.copy()
    for column in _QUARTER_COLUMNS:
        flights[column] = pd.Series(
            [None if pd.isna(value) else str(value) for value in flights[column]],
            index=flights.index,
            dtype=object,
        )
    for column in flights.select_dtypes(include=object).columns:
        flights[column] = flights[column].where(
            flights[column].notna() & flights[column].ne(""), None
        )
    return flights
