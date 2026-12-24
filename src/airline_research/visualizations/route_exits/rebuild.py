"""Rebuild the route-exit reports from the saved events tables, without running the model."""

from pathlib import Path

from ...models.route_exits import CarrierLevel, read_exit_settings
from ...util.parquet_tables import read_table
from ...util.paths import models_dir, outputs_dir
from .report_text import TextReportOptions
from .reporting import write_excel_tables, write_text_report

_TOPIC = "route_exits"
_SUFFIXES = {CarrierLevel.MARKETING: "", CarrierLevel.OPERATOR: "_operating"}


def rebuild_route_exit_reports(
    *, models_base_dir: Path | None = None, output_dir: Path | None = None
) -> tuple[Path, ...]:
    """Write the text report and workbook of each saved events table and return their paths.

    The tables and their run settings are read under ``models_base_dir``, which defaults to
    ``models_dir()``, and the reports are written under ``output_dir``, which defaults to
    ``outputs_dir()``. The operator level's file names end in ``_operating``. No saved table,
    or a saved table without its settings file, raises ``FileNotFoundError`` before anything
    is written.
    """
    source = models_dir() if models_base_dir is None else models_base_dir
    destination = outputs_dir() if output_dir is None else output_dir
    tables = {level: source / _TOPIC / f"exit_events_{level}.parquet" for level in CarrierLevel}
    saved = {level: path for level, path in tables.items() if path.is_file()}
    if not saved:
        missing = " and ".join(str(path) for path in tables.values())
        raise FileNotFoundError(
            f"No saved route-exit events table: {missing} are missing; create one with "
            "`uv run airline-research model --only route_exits`."
        )
    # Every level is read before the first write, so a missing file leaves no partial report.
    loaded = [
        (level, read_table(_TOPIC, path.stem, base_dir=source), read_exit_settings(path))
        for level, path in saved.items()
    ]

    written: list[Path] = []
    for level, events, settings in loaded:
        text = destination / f"airline_route_exits{_SUFFIXES[level]}.txt"
        workbook = destination / f"route_exit_summary_tables{_SUFFIXES[level]}.xlsx"
        write_text_report(events, text, options=TextReportOptions(**settings))
        write_excel_tables(events, workbook)
        written += [text, workbook]
    return tuple(written)
