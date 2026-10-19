"""Monthly route-exit use case exercises both carrier modes without reports."""

import argparse
import csv
from pathlib import Path

import pytest

from airline_research.route_exits.data import (
    load_marketing_monthly_routes,
    load_monthly_routes,
)
from airline_research.route_exits.domain import CarrierLevel, MonthlyExitOptions
from airline_research.route_exits.use_cases import run_monthly_exit_analysis


@pytest.fixture
def route_case(mode: str, tmp_path: Path) -> MonthlyExitOptions:
    source = tmp_path.joinpath(f"{mode}.csv")
    with source.open("w", newline="") as stream:
        writer = csv.writer(stream)
        if mode == "marketing":
            writer.writerow(
                (
                    "YEAR",
                    "MONTH",
                    "MKT_UNIQUE_CARRIER",
                    "OP_UNIQUE_CARRIER",
                    "ORIGIN",
                    "DEST",
                    "CANCELLED",
                )
            )
        else:
            writer.writerow(
                (
                    "YEAR",
                    "MONTH",
                    "ORIGIN",
                    "DEST",
                    "UNIQUE_CARRIER",
                    "DEPARTURES_PERFORMED",
                    "SEATS",
                    "PASSENGERS",
                    "CLASS",
                )
            )
        for year, carrier in ((2021, "AA"), (2022, "DL")):
            for month in range(1, 13):
                if mode == "marketing":
                    writer.writerow((year, month, carrier, carrier, "AAA", "BBB", 0))
                else:
                    writer.writerow(
                        (year, month, "AAA", "BBB", carrier, 1, 100, 80, "F")
                    )
    return MonthlyExitOptions(
        t100=(str(source),),
        carrier_level=CarrierLevel(mode),
        marketing_data=source.parent,
        output=tmp_path.joinpath("report.txt"),
        excel_output=tmp_path.joinpath("summary.xlsx"),
        start_month="2021-01",
        end_month="2022-12",
    )


@pytest.mark.parametrize(
    "mode",
    [
        pytest.param("marketing", id="marketing"),
        pytest.param("operator", id="operator"),
    ],
)
def test_monthly_exit_use_case_keeps_report_generation_at_cli_boundary(
    route_case: MonthlyExitOptions, mode: str
) -> None:
    events, rows_read = run_monthly_exit_analysis(route_case)

    assert len(events) == 1
    assert events["carrier"].tolist() == ["AA"]
    assert rows_read == 24
    assert not route_case.output.exists()
    assert not route_case.excel_output.exists()


@pytest.fixture
def partial_loader_arguments(
    route_case: MonthlyExitOptions, mode: str
) -> argparse.Namespace:
    if mode == "marketing":
        return argparse.Namespace(
            marketing_data=route_case.marketing_data,
            directional=False,
            start_month=route_case.start_month,
            end_month=route_case.end_month,
            min_active_departures=1,
        )
    return argparse.Namespace(
        t100=route_case.t100,
        all_service_classes=False,
        service_classes=("F",),
        directional=False,
        start_month=route_case.start_month,
        end_month=route_case.end_month,
        min_active_departures=1,
    )


@pytest.mark.parametrize(
    "mode",
    [
        pytest.param("marketing", id="marketing"),
        pytest.param("operator", id="operator"),
    ],
)
def test_legacy_monthly_loaders_accept_partial_namespaces(
    partial_loader_arguments: argparse.Namespace, mode: str
) -> None:
    result = (
        load_marketing_monthly_routes(partial_loader_arguments)
        if mode == "marketing"
        else load_monthly_routes(partial_loader_arguments)
    )
    assert result[-1] == 24
    assert len(result[0]) == 24
