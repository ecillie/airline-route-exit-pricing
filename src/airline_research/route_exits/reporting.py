"""Text and Excel reporting for monthly airline route exits."""

import argparse
from pathlib import Path
from typing import Any

import pandas as pd

from . import report_excel, report_tables, report_text
from .domain import MonthlyExitOptions


def format_number(value: Any) -> str:
    return report_text.format_number(value)


def write_text_report(
    events: pd.DataFrame,
    output: Path,
    *,
    args: argparse.Namespace,
    rows_read: int,
) -> None:
    write_text_report_with_options(events, output, options=args, rows_read=rows_read)


def write_text_report_with_options(
    events: pd.DataFrame,
    output: Path,
    *,
    options: MonthlyExitOptions | argparse.Namespace,
    rows_read: int,
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    text_options = report_text.TextReportOptions(
        directional=options.directional,
        carrier_level=options.carrier_level,
        all_service_classes=options.all_service_classes,
        service_classes=tuple(options.service_classes),
        min_active_departures=options.min_active_departures,
        min_absence_months=options.min_absence_months,
        min_active_months_before_exit=options.min_active_months_before_exit,
        min_performed_flights_before_exit=options.min_performed_flights_before_exit,
        require_competing_airline_at_exit=options.require_competing_airline_at_exit,
    )
    text = report_text.build_text_report(events, options=text_options, rows_read=rows_read)
    output.write_text(text, encoding="utf-8")


def build_summary_tables(events: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    return report_tables.build_summary_tables(events)


def build_event_table(events: pd.DataFrame) -> pd.DataFrame:
    return report_tables.build_event_table(events)


def write_excel_tables(events: pd.DataFrame, output: Path) -> None:
    report_excel.write_excel_tables(
        events,
        output,
        build_event_table=build_event_table,
        build_summary_tables=build_summary_tables,
    )
