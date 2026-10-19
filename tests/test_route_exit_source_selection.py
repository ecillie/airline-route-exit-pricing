"""Monthly source filenames retain conservative range selection."""

from pathlib import Path

import pandas as pd
import pytest

from airline_research.route_exits.source_selection import select_files_for_month_range


def month_period(value: str | None) -> pd.Period | None:
    if value is None:
        return None
    period = pd.Period(value, freq="M")
    assert isinstance(period, pd.Period)
    return period


@pytest.fixture
def source_paths() -> tuple[Path, ...]:
    return (
        Path("T100_2021_12.csv"),
        Path("T100_2022_02.csv"),
        Path("T100_2022_03.csv"),
        Path("T100_2023_01.csv"),
        Path("T100_2022.csv"),
        Path("T100_unknown.csv"),
    )


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        pytest.param(
            None,
            None,
            (
                "T100_2021_12.csv",
                "T100_2022_02.csv",
                "T100_2022_03.csv",
                "T100_2023_01.csv",
                "T100_2022.csv",
                "T100_unknown.csv",
            ),
            id="unbounded",
        ),
        pytest.param(
            "2022-02",
            "2022-03",
            (
                "T100_2022_02.csv",
                "T100_2022_03.csv",
                "T100_2022.csv",
                "T100_unknown.csv",
            ),
            id="inclusive-months-and-unknown",
        ),
    ],
)
def test_month_range_keeps_possible_sources_in_discovery_order(
    source_paths: tuple[Path, ...],
    start: str | None,
    end: str | None,
    expected: tuple[str, ...],
) -> None:
    selected = select_files_for_month_range(
        list(source_paths),
        label="T-100 input",
        start=month_period(start),
        end=month_period(end),
    )

    assert tuple(path.name for path in selected) == expected


def test_month_range_rejects_proven_nonoverlap() -> None:
    files = (Path("T100_2021_12.csv"), Path("T100_2023.csv"))

    with pytest.raises(
        FileNotFoundError, match="No T-100 input files overlap the requested period"
    ):
        select_files_for_month_range(
            list(files),
            label="T-100 input",
            start=month_period("2022-02"),
            end=month_period("2022-03"),
        )
