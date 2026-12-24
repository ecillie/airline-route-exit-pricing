"""The route-exit reports are rebuilt from the saved events tables and run settings."""

from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from airline_research.models.route_exits import CarrierLevel, run_exit_model
from airline_research.route_exits import cli
from airline_research.util.parquet_tables import write_table
from airline_research.visualizations.route_exits import rebuild
from airline_research.visualizations.route_exits.rebuild import rebuild_route_exit_reports

MONTHS = pd.period_range("2018-01", "2020-12", freq="M")
SUFFIXES = {CarrierLevel.MARKETING: "", CarrierLevel.OPERATOR: "_operating"}
SETTINGS = [
    "--min-absence-months",
    "6",
    "--min-active-months-before-exit",
    "9",
    "--min-performed-flights-before-exit",
    "4",
    "--require-competing-airline-at-exit",
]


def write_cleaned(base_dir: Path) -> None:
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


def sheet_values(path: Path) -> dict[str, list[tuple[object, ...]]]:
    workbook = openpyxl.load_workbook(path)
    return {sheet.title: list(sheet.values) for sheet in workbook}


def save_events(tmp_path: Path, level: CarrierLevel) -> Path:
    write_cleaned(tmp_path / "cleaned")
    run_exit_model(
        carrier_level=level, cleaned_base_dir=tmp_path / "cleaned", base_dir=tmp_path / "models"
    )
    return tmp_path / "models" / "route_exits" / f"exit_events_{level}.parquet"


@pytest.mark.parametrize("level", list(CarrierLevel))
def test_rebuilt_reports_equal_the_commands_without_the_model(tmp_path, monkeypatch, level):
    write_cleaned(tmp_path / "cleaned")
    folders = {"cleaned_base_dir": tmp_path / "cleaned", "base_dir": tmp_path / "models"}
    monkeypatch.setattr(
        cli, "run_exit_model", lambda **settings: run_exit_model(**settings, **folders)
    )
    command_text = tmp_path / "command.txt"
    command_workbook = tmp_path / "command.xlsx"
    cli.main(
        [
            "--carrier-level",
            level.value,
            "--output",
            str(command_text),
            "--excel-output",
            str(command_workbook),
            *SETTINGS,
        ]
    )
    for path in (tmp_path / "cleaned" / "route_exits").iterdir():
        path.unlink()

    written = rebuild_route_exit_reports(
        models_base_dir=tmp_path / "models", output_dir=tmp_path / "outputs"
    )

    suffix = SUFFIXES[level]
    text = tmp_path / "outputs" / f"airline_route_exits{suffix}.txt"
    workbook = tmp_path / "outputs" / f"route_exit_summary_tables{suffix}.xlsx"
    assert written == (text, workbook)
    assert text.read_text() == command_text.read_text()
    assert "at least 6 consecutive inactive months\n" in text.read_text()
    assert "Minimum active months in prior 12: 9\n" in text.read_text()
    assert "Minimum performed flights in prior 12: 4\n" in text.read_text()
    assert "Competition at exit: required;" in text.read_text()
    assert sheet_values(workbook) == sheet_values(command_workbook)


def test_both_saved_levels_are_rebuilt_under_the_default_folders(tmp_path, monkeypatch):
    for level in CarrierLevel:
        save_events(tmp_path, level)
    monkeypatch.setattr(rebuild, "models_dir", lambda: tmp_path / "models")
    monkeypatch.setattr(rebuild, "outputs_dir", lambda: tmp_path / "outputs")

    written = rebuild_route_exit_reports()

    assert [path.name for path in written] == [
        "airline_route_exits.txt",
        "route_exit_summary_tables.xlsx",
        "airline_route_exits_operating.txt",
        "route_exit_summary_tables_operating.xlsx",
    ]
    assert all(path.parent == tmp_path / "outputs" and path.is_file() for path in written)


def test_no_saved_table_is_named_and_nothing_is_written(tmp_path):
    with pytest.raises(FileNotFoundError) as raised:
        rebuild_route_exit_reports(
            models_base_dir=tmp_path / "models", output_dir=tmp_path / "outputs"
        )

    assert "exit_events_marketing.parquet" in str(raised.value)
    assert "exit_events_operator.parquet" in str(raised.value)
    assert not (tmp_path / "outputs").exists()


def test_missing_settings_file_is_named_and_no_level_is_written(tmp_path):
    save_events(tmp_path, CarrierLevel.MARKETING)
    settings = save_events(tmp_path, CarrierLevel.OPERATOR).with_suffix(".settings.json")
    settings.unlink()

    with pytest.raises(FileNotFoundError) as raised:
        rebuild_route_exit_reports(
            models_base_dir=tmp_path / "models", output_dir=tmp_path / "outputs"
        )

    assert settings.name in str(raised.value)
    assert not (tmp_path / "outputs").exists()
