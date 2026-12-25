"""Coverage, merge and affected-row diagnostics of the flight panel."""

import json
from pathlib import Path

import pandas as pd

from ...cleaning.flights import MERGE_KEYS
from ...util.parquet_tables import write_table

# Excel's sheet limit, header row included.
EXCEL_MAX_ROWS = 1_048_576


def _coverage_table(flights: pd.DataFrame, group_columns: list[str]) -> pd.DataFrame:
    audit = flights.copy()
    audit["db1b_matched_in_coverage"] = audit["db1b_matched"] * audit["db1b_in_coverage"]
    audit["affected_with_fare"] = audit["affected"] * audit["db1b_matched"]
    table = audit.groupby(group_columns, as_index=False, observed=True).agg(
        observations=("route", "size"),
        t100_matched_rows=("t100_matched", "sum"),
        db1b_coverage_rows=("db1b_in_coverage", "sum"),
        db1b_matched_rows=("db1b_matched_in_coverage", "sum"),
        affected_rows=("affected", "sum"),
        affected_rows_with_fare=("affected_with_fare", "sum"),
    )
    table["t100_match_rate"] = table["t100_matched_rows"] / table["observations"]
    table["db1b_match_rate_in_coverage"] = table["db1b_matched_rows"] / table[
        "db1b_coverage_rows"
    ].replace(0, pd.NA)
    return table


def _write_coverage_workbook(path: Path, sheets: dict[str, pd.DataFrame]) -> None:
    for name, table in sheets.items():
        if len(table) >= EXCEL_MAX_ROWS:
            raise ValueError(
                f"Sheet {name} has {len(table)} rows; an Excel sheet holds "
                f"{EXCEL_MAX_ROWS - 1} below the header"
            )

    temporary_path = path.with_name(f".{path.stem}.tmp.xlsx")
    with pd.ExcelWriter(temporary_path) as writer:
        for name, table in sheets.items():
            table.to_excel(writer, sheet_name=name, index=False)
    temporary_path.replace(path)


def write_diagnostics(flights: pd.DataFrame, diagnostics_dir: Path) -> dict[str, Path]:
    """Write the panel's diagnostics under ``diagnostics_dir`` and return their paths.

    Duplicate merge keys raise ``ValueError`` after the files are written, so they can be
    inspected.
    """
    diagnostics_dir.mkdir(parents=True, exist_ok=True)

    by_carrier = _coverage_table(flights, ["carrier"])
    by_quarter = _coverage_table(flights, ["year", "quarter"])
    affected = flights.loc[flights["affected"].eq(1)].reset_index(drop=True)
    event_keys = [
        "route",
        "carrier",
        "airline",
        "exit_start_month",
        "return_month",
        "exit_status",
    ]
    available_event_keys = [column for column in event_keys if column in affected]
    if affected.empty:
        event_summary = pd.DataFrame(
            columns=pd.Index(
                available_event_keys
                + [
                    "first_affected_quarter",
                    "last_affected_quarter",
                    "affected_observations",
                    "affected_departures",
                    "affected_db1b_passengers",
                ]
            )
        )
    else:
        event_summary = affected.groupby(
            available_event_keys,
            as_index=False,
            dropna=False,
            observed=True,
        ).agg(
            first_affected_quarter=("year_quarter", "min"),
            last_affected_quarter=("year_quarter", "max"),
            affected_observations=("route", "size"),
            affected_departures=("departures", "sum"),
            affected_db1b_passengers=("db1b_passengers", "sum"),
        )
    workbook_path = diagnostics_dir / "coverage_diagnostics.xlsx"
    _write_coverage_workbook(
        workbook_path,
        {
            "merge_coverage_by_carrier": by_carrier,
            "merge_coverage_by_quarter": by_quarter,
            "affected_event_summary": event_summary,
        },
    )
    affected_path = write_table(
        affected, diagnostics_dir.name, "affected_observations", base_dir=diagnostics_dir.parent
    )

    duplicate_keys = int(flights.duplicated(list(MERGE_KEYS)).sum())
    periods = pd.PeriodIndex(
        flights["year"].astype(int).astype(str) + "Q" + flights["quarter"].astype(int).astype(str),
        freq="Q",
    )
    db1b_coverage_rows = int(flights["db1b_in_coverage"].sum())
    db1b_matched_in_coverage = int(
        (flights["db1b_matched"].eq(1) & flights["db1b_in_coverage"].eq(1)).sum()
    )
    diagnostics = {
        "rows": int(len(flights)),
        "columns": int(len(flights.columns)),
        "duplicate_merge_keys": duplicate_keys,
        "first_period": str(periods.min()),
        "last_period": str(periods.max()),
        "carriers": sorted(flights["carrier"].dropna().unique().tolist()),
        "t100_matched_rows": int(flights["t100_matched"].sum()),
        "t100_match_rate": float(flights["t100_matched"].mean()),
        "db1b_coverage_rows": db1b_coverage_rows,
        "db1b_matched_rows_in_coverage": db1b_matched_in_coverage,
        "db1b_match_rate_in_coverage": (
            db1b_matched_in_coverage / db1b_coverage_rows if db1b_coverage_rows else None
        ),
        "structural_db1b_missing_rows_after_2025q2": int(flights["db1b_in_coverage"].eq(0).sum()),
        "affected_rows": int(flights["affected"].sum()),
        "affected_events": int(len(event_summary)),
        "unclassified_carrier_rows": int(flights["is_carrier_type_classified"].eq(0).sum()),
        "t100_attribution_method_counts": {
            str(key): int(value)
            for key, value in flights["t100_attribution_method"]
            .fillna("unmatched")
            .value_counts()
            .sort_index()
            .items()
        },
    }
    diagnostics_path = diagnostics_dir / "diagnostics.json"
    with diagnostics_path.open("w") as handle:
        json.dump(diagnostics, handle, indent=2)
        handle.write("\n")

    if duplicate_keys:
        raise ValueError(f"Final panel has {duplicate_keys} duplicate merge keys")
    return {
        "diagnostics": diagnostics_path,
        "coverage_diagnostics": workbook_path,
        "affected_observations": affected_path,
    }
