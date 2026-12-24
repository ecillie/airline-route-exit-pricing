"""The route-exit command runs the exit model on the cleaned tables and writes its reports."""

import runpy
import socket
import sys
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from airline_research.models.route_exits import CarrierLevel, run
from airline_research.route_exits import cli
from airline_research.route_exits.cli import main, parse_args
from airline_research.util.parquet_tables import read_table, write_table

SCRIPT = Path(__file__).resolve().parents[2] / "identify_airline_route_exits.py"
MONTHS = pd.period_range("2018-01", "2020-12", freq="M")


@pytest.fixture(autouse=True)
def folders(tmp_path, monkeypatch):
    """Point the model at empty data folders, run in an empty folder, and refuse the network."""

    def refuse(*args, **kwargs):
        raise AssertionError("the command opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(run, "cleaned_dir", lambda: tmp_path / "cleaned")
    monkeypatch.setattr(run, "models_dir", lambda: tmp_path / "models")
    monkeypatch.setattr(cli, "outputs_dir", lambda: tmp_path / "outputs")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def write_cleaned(base_dir):
    """AA leaves AUS-BOS after a year while DL stays on it."""
    monthly = pd.DataFrame(
        [
            {
                "route": "AUS-BOS",
                "airport_1": "AUS",
                "airport_2": "BOS",
                "city_1": "Austin, TX",
                "city_2": "Boston, MA",
                "carrier": carrier,
                "carrier_name": name,
                "month": month,
                "active": True,
                "departures": 2.0,
                "seats": 200.0,
                "passengers": 160.0,
            }
            for carrier, name, flown in (
                ("AA", "American Airlines", MONTHS[:12]),
                ("DL", "Delta Air Lines", MONTHS),
            )
            for month in flown
        ]
    )
    detail = pd.DataFrame(
        {
            "route": "AUS-BOS",
            "carrier": "AA",
            "month": MONTHS[:12],
            "operator": "MQ",
            "performed_flights": 2,
        }
    )
    for name, frame in (
        ("marketing_monthly_routes", monthly),
        ("operator_monthly_routes", monthly),
        ("marketing_operator_detail", detail),
    ):
        write_table(frame, "route_exits", name, base_dir=base_dir)


@pytest.mark.parametrize("level", list(CarrierLevel))
def test_writes_the_events_table_and_both_reports(folders, level):
    write_cleaned(folders / "cleaned")

    assert main(["--carrier-level", level.value]) == 0

    events = read_table("route_exits", f"exit_events_{level}", base_dir=folders / "models")
    assert list(events["carrier"]) == ["AA"]
    header = (folders / "outputs/airline_route_exits.txt").read_text().split("\n\n1. ")[0]
    service = (
        [
            "Service included: BTS Marketing Carrier On-Time scheduled domestic flights; "
            "cancelled flights do not establish active service"
        ]
        if level is CarrierLevel.MARKETING
        else []
    )
    assert header.splitlines() == [
        "AIRLINE NONSTOP ROUTE EXIT EVENTS",
        "",
        f"Carrier level: {level}",
        "Connecting options: ignored; only nonstop flight records are examined",
        *service,
        "Exit requirement: at least 12 consecutive inactive months",
        "Minimum active months in prior 12: 12",
        "Minimum performed flights in prior 12: 10",
        "Competition at exit: recorded as a statistic only and not required for an event "
        "to qualify",
        "Route-continuation measure: consecutive months beginning in the exit-start month with "
        "at least one different airline performing a nonstop flight on the exact airport pair; "
        "ends at the first month with no other airline",
        "Qualifying exit episodes: 1",
    ]
    workbook = openpyxl.load_workbook(folders / "outputs/route_exit_summary_tables.xlsx")
    assert workbook["Exit Events"]["D6"].value == "AA"


def test_model_settings_reach_the_model_and_the_report(folders):
    write_cleaned(folders / "cleaned")

    main(
        [
            "--min-performed-flights-before-exit",
            "25",
            "--output",
            "exits.txt",
            "--excel-output",
            "exits.xlsx",
        ]
    )

    report = (folders / "exits.txt").read_text()
    assert "Minimum performed flights in prior 12: 25\n" in report
    assert report.endswith("Qualifying exit episodes: 0\n")
    assert (folders / "exits.xlsx").is_file()
    assert not (folders / "outputs").exists()


def test_missing_cleaned_table_stops_with_the_cleaning_command(folders, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT)])

    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(str(SCRIPT), run_name="__main__")

    assert stopped.value.code == 2
    message = capsys.readouterr().err
    assert "uv run python -m airline_research.cleaning.run_all --only route_exits" in message
    assert not (folders / "outputs").exists()
    assert not (folders / "models").exists()


@pytest.mark.parametrize(
    "option",
    [
        "--t100",
        "--marketing-data",
        "--download-marketing-data",
        "--min-active-departures",
        "--service-classes",
        "--all-service-classes",
        "--directional",
        "--start-month",
        "--end-month",
    ],
)
def test_raw_data_and_cleaning_options_are_refused(option, capsys):
    with pytest.raises(SystemExit):
        parse_args([option, "x"])

    assert f"unrecognized arguments: {option}" in capsys.readouterr().err
