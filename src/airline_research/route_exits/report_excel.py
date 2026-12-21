"""Write monthly route-exit workbooks."""

from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import pandas as pd


def write_excel_tables(
    events: pd.DataFrame,
    output: Path,
    *,
    build_event_table: Callable[[pd.DataFrame], pd.DataFrame],
    build_summary_tables: Callable[[pd.DataFrame], tuple[pd.DataFrame, pd.DataFrame]],
) -> None:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.worksheet.table import Table, TableStyleInfo
    except ImportError as exc:
        raise RuntimeError(
            "Excel output requires openpyxl. Install the project dependencies with `uv sync`."
        ) from exc

    event_table = build_event_table(events)
    airline_table, airport_table = build_summary_tables(events)
    workbook = Workbook()
    workbook.remove(workbook.active)
    source_url = "https://www.transtats.bts.gov/Fields.asp?gnoyr_VQ=FGK"
    navy = "17365D"
    white = "FFFFFF"
    gray = "5B6573"
    thin_border = Border(bottom=Side(style="thin", color="B4C7E7"))

    def prepare_sheet(name: str, title: str, subtitle: str):
        sheet = workbook.create_sheet(name)
        sheet.sheet_view.showGridLines = False
        sheet["A1"] = title
        sheet["A1"].font = Font(bold=True, size=18, color=navy)
        sheet["A2"] = subtitle
        sheet["A2"].font = Font(italic=True, size=10, color=gray)
        sheet["A3"] = f"Source: {source_url}"
        sheet["A3"].hyperlink = source_url
        sheet["A3"].style = "Hyperlink"
        return sheet

    def write_frame(
        sheet,
        frame: pd.DataFrame,
        *,
        table_name: str,
        widths: Sequence[float],
        header_height: float,
        row_height: float | None,
        wrap_all: bool = False,
    ) -> tuple[int, int]:
        header_row = 5
        for column_index, header in enumerate(frame.columns, start=1):
            cell = sheet.cell(header_row, column_index, header)
            cell.fill = PatternFill("solid", fgColor=navy)
            cell.font = Font(bold=True, color=white)
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        sheet.row_dimensions[header_row].height = header_height
        for row_index, row in enumerate(
            frame.itertuples(index=False, name=None), start=header_row + 1
        ):
            for column_index, value in enumerate(row, start=1):
                if isinstance(value, np.generic):
                    value = value.item()
                cell = sheet.cell(row_index, column_index, value)
                cell.border = thin_border
                cell.alignment = Alignment(vertical="top", wrap_text=wrap_all)
            if row_height is not None:
                sheet.row_dimensions[row_index].height = row_height
        final_row = header_row + max(len(frame), 1)
        final_column = len(frame.columns)
        if len(frame):
            end_cell = sheet.cell(final_row, final_column).coordinate
            excel_table = Table(displayName=table_name, ref=f"A{header_row}:{end_cell}")
            excel_table.tableStyleInfo = TableStyleInfo(
                name="TableStyleMedium2",
                showFirstColumn=False,
                showLastColumn=False,
                showRowStripes=True,
                showColumnStripes=False,
            )
            sheet.add_table(excel_table)
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[sheet.cell(1, index).column_letter].width = width
        sheet.freeze_panes = "A6"
        return final_row, final_column

    event_sheet = prepare_sheet(
        "Exit Events",
        "Nonstop Route Exit Events and Continuing Service",
        (
            f"{len(events):,} qualifying events. Other-airline service on the "
            "exact nonstop airport pair is reported as a statistic, not a filter."
        ),
    )
    event_widths = [
        16,
        12,
        12,
        14,
        24,
        17,
        17,
        18,
        58,
        16,
        24,
        22,
        22,
        32,
        62,
        25,
        58,
        22,
        16,
        18,
        32,
    ]
    event_final_row, _ = write_frame(
        event_sheet,
        event_table,
        table_name="NonstopExitEvents",
        widths=event_widths,
        header_height=42,
        row_height=None,
        wrap_all=True,
    )
    for row in range(6, event_final_row + 1):
        wrapped_text_specs = ((9, 75), (15, 80), (17, 75))
        estimated_lines = max(
            max(
                1,
                (
                    len(str(event_sheet.cell(row, column).value or ""))
                    + characters_per_line
                    - 1
                )
                // characters_per_line,
            )
            for column, characters_per_line in wrapped_text_specs
        )
        event_sheet.row_dimensions[row].height = min(150, max(48, estimated_lines * 15))
        for column in (10, 11, 12, 16, 20):
            event_sheet.cell(row, column).number_format = "#,##0"

    summary_specs = (
        (
            "By Airline",
            "Affected Routes by Marketing Airline",
            (
                f"{len(events):,} qualifying exit events; flight totals cover each "
                "event's 12-month pre-exit window."
            ),
            airline_table,
            "AirlineExitSummary",
            [14, 25, 16, 14, 20, 85],
            105,
            (6,),
        ),
        (
            "By Airport",
            "Affected Routes and Airlines by Airport",
            (
                "Each route is attributed to both endpoint airports; flight totals "
                "therefore should not be summed across airports."
            ),
            airport_table,
            "AirportExitSummary",
            [12, 16, 17, 14, 20, 48, 70],
            72,
            (6, 7),
        ),
    )
    for (
        name,
        title,
        subtitle,
        frame,
        table_name,
        widths,
        row_height,
        wrap_columns,
    ) in summary_specs:
        sheet = prepare_sheet(name, title, subtitle)
        final_row, final_column = write_frame(
            sheet,
            frame,
            table_name=table_name,
            widths=widths,
            header_height=28,
            row_height=row_height,
        )
        for row in range(6, final_row + 1):
            for column in range(3, min(5, final_column) + 1):
                sheet.cell(row, column).number_format = "#,##0"
            for column in wrap_columns:
                sheet.cell(row, column).alignment = Alignment(
                    wrap_text=True, vertical="top"
                )

    output.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(output)
