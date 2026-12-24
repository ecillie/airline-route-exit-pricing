"""The ulcc exits run over cleaned tables, and the command that wraps it."""

import json

import pandas as pd
import pytest

from airline_research.cleaning.output import write_table
from airline_research.models.ulcc import ExitRules, run, run_ulcc_exit_model
from airline_research.ulcc import cli
from airline_research.util.parquet_tables import read_table

QUARTERS = pd.period_range("2019Q1", "2021Q2", freq="Q")
KEYS = {"market": "ATL-ORD", "airport_1": "ATL", "airport_2": "ORD"}
TABLES = ("carrier_market_quarters", "exit_events", "market_quarter_panel")


def write_cleaned(base_dir):
    """NK leaves after 2019Q4 while DL keeps serving the market."""
    segments = [
        {
            **KEYS,
            "carrier": carrier,
            "quarter": quarter,
            "departures": 5.0,
            "seats": 100.0,
            "passengers": 80.0,
            "distance": 600.0,
            "arr_delay_total": 0.0,
            "cancellations": 0.0,
            "active": True,
        }
        for carrier, flown in (("DL", QUARTERS), ("NK", QUARTERS[:4]))
        for quarter in flown
    ]
    fares = [{**KEYS, "quarter": quarter, "average_fare": 100.0} for quarter in QUARTERS]
    for table, rows in (
        ("t100_carrier_market_quarters", segments),
        ("db1b_market_quarters", fares),
    ):
        write_table(pd.DataFrame(rows), "ulcc", table, base_dir=base_dir)
    return base_dir


@pytest.fixture
def cleaned(tmp_path):
    return write_cleaned(tmp_path / "cleaned")


def test_defaults_write_the_tables_and_diagnostics_under_models(cleaned, tmp_path, monkeypatch):
    models = tmp_path / "models"
    monkeypatch.setattr(run, "cleaned_dir", lambda: cleaned)
    monkeypatch.setattr(run, "models_dir", lambda: models)

    paths = run_ulcc_exit_model()

    expected = {name: models / "ulcc" / f"{name}.parquet" for name in TABLES}
    expected["diagnostics"] = models / "ulcc" / "diagnostics.json"
    assert paths == expected
    assert sorted((models / "ulcc").iterdir()) == sorted(expected.values())
    events = read_table("ulcc", "exit_events", base_dir=models)
    assert list(events["event_id"]) == ["ATL-ORD_NK_2020Q1"]
    assert len(read_table("ulcc", "carrier_market_quarters", base_dir=models)) == 14
    panel = read_table("ulcc", "market_quarter_panel", base_dir=models)
    assert list(panel["post"]) == [0] * 4 + [1] * 6
    assert json.loads(paths["diagnostics"].read_text()) == {
        "panel_rows": 10,
        "panel_markets": 1,
        "candidate_exit_events": 1,
        "treated_markets": 1,
        "exits_by_carrier": {"NK": 1},
        "first_quarter": "2019Q1",
        "last_quarter": "2021Q2",
        "ulcc_codes": ["F9", "G4", "NK"],
        "exit_rules": {
            "min_pre_quarters": 4,
            "min_post_quarters": 5,
            "min_pre_departures": 12,
            "min_pre_active_quarters": 4,
            "max_gap_quarters": 0,
            "require_other_service_quarters": 5,
        },
    }


def test_quarter_range_is_inclusive_and_limits_both_tables(cleaned, tmp_path):
    paths = run_ulcc_exit_model(
        start_quarter="2019Q2",
        end_quarter="2021Q1",
        rules=ExitRules(3, 5, 12, 3, 0, 5),
        cleaned_base_dir=cleaned,
        base_dir=tmp_path / "out",
    )

    summary = json.loads(paths["diagnostics"].read_text())
    assert (summary["first_quarter"], summary["last_quarter"]) == ("2019Q2", "2021Q1")
    assert summary["panel_rows"] == 8
    assert summary["candidate_exit_events"] == 1


@pytest.mark.parametrize("missing", ["t100_carrier_market_quarters", "db1b_market_quarters"])
def test_command_missing_cleaned_table_names_it_and_writes_nothing(
    cleaned, tmp_path, monkeypatch, missing
):
    (cleaned / "ulcc" / f"{missing}.parquet").unlink()
    monkeypatch.setattr(run, "cleaned_dir", lambda: cleaned)
    monkeypatch.setattr(run, "models_dir", lambda: tmp_path / "out")

    with pytest.raises(FileNotFoundError) as error:
        cli.main([])

    assert str(cleaned / "ulcc" / f"{missing}.parquet") in str(error.value)
    assert "python -m airline_research.cleaning.run_all --only ulcc" in str(error.value)
    assert not (tmp_path / "out").exists()


def test_command_without_fares_in_range_says_so_and_writes_nothing(cleaned, tmp_path, monkeypatch):
    fares = pd.DataFrame([{**KEYS, "quarter": QUARTERS[0], "average_fare": 100.0}])
    write_table(fares, "ulcc", "db1b_market_quarters", base_dir=cleaned)
    monkeypatch.setattr(run, "cleaned_dir", lambda: cleaned)
    monkeypatch.setattr(run, "models_dir", lambda: tmp_path / "out")

    with pytest.raises(ValueError, match="No cleaned DB1B fare rows from 2019Q2 to the last"):
        cli.main(["--start-quarter", "2019Q2"])

    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--min-pre-quarters", "0"], "at least 1 quarter"),
        (["--min-pre-active-quarters", "5"], "cannot exceed"),
        (["--max-gap-quarters", "-1"], "cannot be negative"),
        (["--require-other-service-quarters", "-1"], "cannot be negative"),
        (["--ulcc", "F9"], "No ULCC observations"),
    ],
)
def test_command_rejected_settings_write_nothing(cleaned, tmp_path, monkeypatch, options, message):
    monkeypatch.setattr(run, "cleaned_dir", lambda: cleaned)
    monkeypatch.setattr(run, "models_dir", lambda: tmp_path / "out")

    with pytest.raises(ValueError, match=message):
        cli.main(options)

    assert not (tmp_path / "out").exists()


def test_command_passes_its_options_and_prints_the_diagnostics(
    cleaned, tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(run, "cleaned_dir", lambda: cleaned)
    monkeypatch.setattr(run, "models_dir", lambda: tmp_path)

    assert cli.main(["--ulcc", " nk ", "--end-quarter", "2021Q1"]) == 0

    text = (tmp_path / "ulcc" / "diagnostics.json").read_text()
    assert json.loads(text)["ulcc_codes"] == ["NK"]
    assert json.loads(text)["last_quarter"] == "2021Q1"
    assert capsys.readouterr().out.startswith(text)


@pytest.mark.parametrize(
    "option", ["--t100", "--db1b", "--download", "--fare-min", "--fare-max", "--output-dir"]
)
def test_command_rejects_removed_options(option, capsys):
    with pytest.raises(SystemExit):
        cli.parse_args([option, "1"])

    assert "unrecognized arguments" in capsys.readouterr().err
