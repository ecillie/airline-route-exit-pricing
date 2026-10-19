"""Quarterly ULCC analysis runs with typed options and no export side effects."""

import argparse
import csv
from pathlib import Path

import pytest

from airline_research.ulcc.analysis import (
    aggregate_market_operations,
    build_analysis_panel,
    identify_exits,
)
from airline_research.ulcc.data import load_db1b_aggregated, load_t100_aggregated
from airline_research.ulcc.domain import QuarterlyExitOptions
from airline_research.ulcc.download import (
    download_inputs_with_options,
    requested_period,
)
from airline_research.ulcc.reporting import diagnostics
from airline_research.ulcc.use_cases import (
    QuarterlyExitDependencies,
    run_quarterly_exit_analysis,
)


@pytest.fixture
def quarterly_case(
    tmp_path: Path,
) -> tuple[QuarterlyExitOptions, QuarterlyExitDependencies]:
    t100 = tmp_path.joinpath("t100.csv")
    db1b = tmp_path.joinpath("db1b.csv")
    with t100.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            (
                "YEAR",
                "QUARTER",
                "ORIGIN",
                "DEST",
                "UNIQUE_CARRIER",
                "DEPARTURES_PERFORMED",
                "SEATS",
                "PASSENGERS",
                "DISTANCE",
            )
        )
        for index in range(10):
            carrier = "F9" if index < 4 else "AA"
            writer.writerow(
                (
                    2021 + index // 4,
                    index % 4 + 1,
                    "AAA",
                    "BBB",
                    carrier,
                    4,
                    100,
                    80,
                    500,
                )
            )
    with db1b.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            (
                "YEAR",
                "QUARTER",
                "ORIGIN",
                "DEST",
                "UNIQUE_CARRIER",
                "MARKET_FARE",
                "PASSENGERS",
                "DISTANCE",
            )
        )
        for index in range(10):
            writer.writerow(
                (2021 + index // 4, index % 4 + 1, "AAA", "BBB", "AA", 150, 10, 500)
            )
    options = QuarterlyExitOptions(
        t100=(str(t100),),
        db1b=(str(db1b),),
        output_dir=tmp_path.joinpath("outputs"),
        start_quarter="2021Q1",
        end_quarter="2023Q2",
    )
    dependencies = QuarterlyExitDependencies(
        download=download_inputs_with_options,
        load_t100=load_t100_aggregated,
        load_db1b=load_db1b_aggregated,
        identify=identify_exits,
        aggregate_operations=aggregate_market_operations,
        build_panel=build_analysis_panel,
        diagnostics=diagnostics,
    )
    return options, dependencies


def test_quarterly_use_case_returns_event_without_writing_products(
    quarterly_case: tuple[QuarterlyExitOptions, QuarterlyExitDependencies],
) -> None:
    options, dependencies = quarterly_case
    carrier_market, events, panel, summary = run_quarterly_exit_analysis(
        options, dependencies
    )

    assert len(events) == 1
    assert events["exiting_carrier"].tolist() == ["F9"]
    assert len(carrier_market) == 10
    assert summary["t100_rows_standardized"] == 10
    assert summary["db1b_rows_standardized"] == 10
    assert len(panel) == 10
    assert not options.output_dir.exists()


@pytest.fixture
def partial_quarter_arguments() -> argparse.Namespace:
    return argparse.Namespace(start_quarter="2021Q1", end_quarter="2023Q2")


def test_requested_period_accepts_legacy_partial_namespace(
    partial_quarter_arguments: argparse.Namespace,
) -> None:
    start, end = requested_period(partial_quarter_arguments)
    assert str(start) == "2021Q1"
    assert str(end) == "2023Q2"
