"""The dataset builder flags flights against the exit model's events on cleaned tables."""

import pandas as pd
import pytest

from airline_research.dataset_builder import final_pipeline, identify_exits
from airline_research.dataset_builder.commands.domain import FinalBuildOptions
from airline_research.models.route_exits import run
from airline_research.util.parquet_tables import write_table

MONTHS = pd.period_range("2018-01", "2020-12", freq="M")

# AA leaves AUS-BOS after 2018 and returns in March 2020; ZZ leaves DEN-SLC for good.
SERVICE = (
    ("AUS-BOS", "AA", [*MONTHS[:12], *MONTHS[26:]]),
    ("AUS-BOS", "DL", [*MONTHS]),
    ("DEN-SLC", "ZZ", [*MONTHS[:12]]),
)

# (route, carrier, year, quarter, affected)
FLIGHTS = (
    ("AUS-BOS", "AA", 2018, 4, 0),
    ("AUS-BOS", "AA", 2019, 1, 1),
    ("AUS-BOS", "AA", 2019, 4, 1),
    ("AUS-BOS", "AA", 2020, 1, 0),
    ("AUS-BOS", "DL", 2019, 1, 0),
    ("DEN-SLC", "ZZ", 2018, 4, 0),
    ("DEN-SLC", "ZZ", 2020, 4, 1),
)
EXPECTED = [row[-1] for row in FLIGHTS]


def flight_rows():
    return pd.DataFrame(
        [row[:-1] for row in FLIGHTS], columns=["route", "carrier", "year", "quarter"]
    )


@pytest.fixture
def models(tmp_path, monkeypatch):
    cleaned = tmp_path / "cleaned"
    rows = [
        {
            "route": route,
            "airport_1": route[:3],
            "airport_2": route[4:],
            "city_1": route[:3],
            "city_2": route[4:],
            "carrier": carrier,
            "carrier_name": f"{carrier} Airlines",
            "month": month,
            "active": True,
            "departures": 2,
            "seats": 200.0,
            "passengers": 160.0,
        }
        for route, carrier, months in SERVICE
        for month in months
    ]
    monthly = pd.DataFrame(rows)
    write_table(monthly, "route_exits", "marketing_monthly_routes", base_dir=cleaned)
    operators = monthly[["route", "carrier", "month"]].assign(
        operator=monthly["carrier"], performed_flights=2
    )
    write_table(operators, "route_exits", "marketing_operator_detail", base_dir=cleaned)
    monkeypatch.setattr(run, "cleaned_dir", lambda: cleaned)
    monkeypatch.setattr(run, "models_dir", lambda: tmp_path / "models")
    return tmp_path / "models"


def test_flights_are_flagged_against_events_read_back_from_parquet(models):
    matched = identify_exits.match_flights_exit(flight_rows())

    assert (models / "route_exits" / "exit_events_marketing.parquet").is_file()
    assert matched["affected"].tolist() == EXPECTED


def test_final_build_takes_its_exits_from_the_model(models, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(final_pipeline, "flight_pipeline", lambda raw_data_dir: flight_rows())
    monkeypatch.setattr(final_pipeline, "add_carrier_type", lambda flights, score_path: flights)
    monkeypatch.setattr(final_pipeline, "write_diagnostics", lambda flights, folder: {})

    flights = final_pipeline.final_pipeline_with_options(
        FinalBuildOptions(output_path=tmp_path / "panel.xlsx")
    )

    assert flights["affected"].tolist() == EXPECTED
    assert final_pipeline.EXIT_SOURCE_NOTE in capsys.readouterr().out


def test_final_build_help_says_where_exits_come_from():
    text = " ".join(final_pipeline.build_parser().format_help().split())

    assert "applies to flights only" in text
    assert "Exits come from data/cleaned/route_exits" in text


def test_command_writes_the_flagged_flights(models, tmp_path):
    flight_rows().to_excel(tmp_path / "flights.xlsx", index=False)

    identify_exits.main(
        [
            "--input-path",
            str(tmp_path / "flights.xlsx"),
            "--output-path",
            str(tmp_path / "matched.xlsx"),
        ]
    )

    assert pd.read_excel(tmp_path / "matched.xlsx")["affected"].tolist() == EXPECTED


@pytest.mark.parametrize("option", ["--raw-data-dir", "--download-marketing-data"])
def test_command_has_no_raw_data_or_download_option(option):
    with pytest.raises(SystemExit):
        identify_exits.build_parser().parse_args([option, "x"])


def test_missing_cleaned_table_names_the_cleaning_command(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "cleaned_dir", lambda: tmp_path)

    with pytest.raises(FileNotFoundError, match="uv run airline-research clean --only route_exits"):
        identify_exits.match_flights_exit(flight_rows())
