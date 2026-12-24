"""Text and Excel reporting for monthly airline route exits."""

from pathlib import Path
from typing import Any

import pandas as pd

from . import report_excel, report_tables, report_text


def format_number(value: Any) -> str:
    return report_text.format_number(value)


def write_text_report(
    events: pd.DataFrame,
    output: Path,
    *,
    options: report_text.TextReportOptions,
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    text = report_text.build_text_report(events, options=options)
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
