"""Select monthly source files by the dates their names can establish."""

import re
from pathlib import Path

import pandas as pd


def select_files_for_month_range(
    files: list[Path],
    *,
    label: str,
    start: pd.Period | None,
    end: pd.Period | None,
) -> list[Path]:
    if start is None and end is None:
        return files
    selected: list[Path] = []
    for path in files:
        month_match = re.search(
            r"(?<!\d)(20\d{2})[_-](1[0-2]|0?[1-9])(?!\d)", path.name
        )
        if month_match is not None:
            period = pd.Period(
                f"{month_match.group(1)}-{int(month_match.group(2)):02d}", freq="M"
            )
            assert isinstance(period, pd.Period)
            if start is not None and period.ordinal < start.ordinal:
                continue
            if end is not None and period.ordinal > end.ordinal:
                continue
        else:
            year_match = re.search(r"(?<!\d)(20\d{2})(?!\d)", path.name)
            if year_match is not None:
                year = int(year_match.group(1))
                if start is not None and year < start.year:
                    continue
                if end is not None and year > end.year:
                    continue
        selected.append(path)
    if len(selected) == 0:
        raise FileNotFoundError(f"No {label} files overlap the requested period.")
    return selected
