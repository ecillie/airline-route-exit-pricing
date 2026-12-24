"""The ulcc matching run over the exits run's tables, and the command that wraps it."""

import json

import pandas as pd
import pytest

from airline_research.cleaning.output import write_table
from airline_research.models.ulcc import run as exits_run
from airline_research.models.ulcc import run_ulcc_exit_model
from airline_research.models.ulcc.matching import run, run_ulcc_matching
from airline_research.ulcc import match_cli
from airline_research.util.parquet_tables import read_table

QUARTERS = pd.period_range("2019Q1", "2021Q2", freq="Q")
TABLES = (
    "matched_control_pairs",
    "matching_audit",
    "matching_features",
    "covariate_balance",
    "stacked_event_study_panel",
)


def write_exits(tmp_path, markets):
    """Run the exits stage on markets DL always serves; NK leaves ATL-ORD after 2019Q4."""
    segments, fares = [], []
    for market in markets:
        origin, destination = market.split("-")
        keys = {"market": market, "airport_1": origin, "airport_2": destination}
        fares += [{**keys, "quarter": quarter, "average_fare": 100.0} for quarter in QUARTERS]
        for carrier in ("DL", "NK"):
            leaves = carrier == "NK" and market == "ATL-ORD"
            segments += [
                {
                    **keys,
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
                for quarter in (QUARTERS[:4] if leaves else QUARTERS)
            ]
    for table, rows in (
        ("t100_carrier_market_quarters", segments),
        ("db1b_market_quarters", fares),
    ):
        write_table(pd.DataFrame(rows), "ulcc", table, base_dir=tmp_path / "cleaned")
    models = tmp_path / "models"
    run_ulcc_exit_model(cleaned_base_dir=tmp_path / "cleaned", base_dir=models)
    return models


def test_writes_the_tables_and_diagnostics_beside_the_exits_run(tmp_path, monkeypatch):
    models = write_exits(tmp_path, ["ATL-ORD", "BOS-DEN"])
    exits_diagnostics = (models / "ulcc" / "diagnostics.json").read_text()
    before = set((models / "ulcc").iterdir())
    monkeypatch.setattr(run, "models_dir", lambda: models)

    paths = run_ulcc_matching()

    expected = {name: models / "ulcc" / f"{name}.parquet" for name in TABLES}
    expected["diagnostics"] = models / "ulcc" / "matching_diagnostics.json"
    assert paths == expected
    assert set((models / "ulcc").iterdir()) - before == set(expected.values())
    assert (models / "ulcc" / "diagnostics.json").read_text() == exits_diagnostics
    pairs = read_table("ulcc", "matched_control_pairs", base_dir=models)
    assert list(pairs["control_market"]) == ["BOS-DEN"]
    stacked = read_table("ulcc", "stacked_event_study_panel", base_dir=models)
    assert len(stacked) == 18
    assert list(stacked["quarter"].iloc[:9]) == list(QUARTERS[:9])
    summary = json.loads(paths["diagnostics"].read_text())
    assert summary["matched_events"] == 1
    assert summary["match_settings"]["prospective_controls"] is True


def test_command_passes_its_settings_replaces_results_and_prints(tmp_path, monkeypatch, capsys):
    models = write_exits(tmp_path, ["ATL-ORD", "BOS-DEN", "LAX-SEA"])
    monkeypatch.setattr(run, "models_dir", lambda: models)
    assert match_cli.main([]) == 0
    assert len(read_table("ulcc", "matched_control_pairs", base_dir=models)) == 1
    capsys.readouterr()

    options = ["--controls-per-treated", "2", "--min-pre-departures", "1"]
    assert match_cli.main(options) == 0

    assert len(read_table("ulcc", "matched_control_pairs", base_dir=models)) == 2
    text = (models / "ulcc" / "matching_diagnostics.json").read_text()
    summary = json.loads(text)
    assert summary["match_settings"]["controls_per_treated"] == 2
    assert summary["exit_rules"]["min_pre_departures"] == 1
    assert capsys.readouterr().out.startswith(text)


@pytest.mark.parametrize(
    ("options", "prospective", "balance_tolerance", "max_control_reuse"),
    [
        ([], True, None, None),
        (["--prospective-controls"], True, None, None),
        (["--no-prospective-controls"], False, 0.05, 1),
        (
            ["--no-prospective-controls", "--balance-tolerance", "0.5", "--max-control-reuse", "2"],
            False,
            0.5,
            2,
        ),
        (["--disable-global-balance", "--allow-unlimited-control-reuse"], True, None, None),
    ],
)
def test_command_selects_the_matching_design(
    tmp_path, monkeypatch, options, prospective, balance_tolerance, max_control_reuse
):
    models = write_exits(tmp_path, ["ATL-ORD", "BOS-DEN"])
    monkeypatch.setattr(run, "models_dir", lambda: models)

    assert match_cli.main(options) == 0

    text = (models / "ulcc" / "matching_diagnostics.json").read_text()
    settings = json.loads(text)["match_settings"]
    assert settings.get("prospective_controls", False) is prospective
    assert settings["balance_tolerance"] == balance_tolerance
    assert settings["max_control_reuse"] == max_control_reuse


@pytest.mark.parametrize(
    "missing", ["carrier_market_quarters", "market_quarter_panel", "exit_events"]
)
def test_command_before_the_exits_run_says_what_to_run(tmp_path, monkeypatch, missing):
    models = write_exits(tmp_path, ["ATL-ORD"])
    (models / "ulcc" / f"{missing}.parquet").unlink()
    before = set((models / "ulcc").iterdir())
    monkeypatch.setattr(exits_run, "models_dir", lambda: models)
    monkeypatch.setattr(run, "models_dir", lambda: models)

    with pytest.raises(FileNotFoundError) as error:
        match_cli.main([])

    assert str(models / "ulcc" / f"{missing}.parquet") in str(error.value)
    assert "uv run python expand_ulcc_dataset.py" in str(error.value)
    assert set((models / "ulcc").iterdir()) == before


@pytest.mark.parametrize("options", [["--max-control-reuse", "1"], ["--balance-tolerance", "0.05"]])
def test_command_rejects_constraints_prospective_matching_ignores(options, capsys):
    with pytest.raises(SystemExit):
        match_cli.main(options)

    error = capsys.readouterr().err
    assert f"{options[0]} applies only with --no-prospective-controls" in error


@pytest.mark.parametrize("option", ["--input-dir", "--output-dir"])
def test_command_rejects_folder_options(option, capsys):
    with pytest.raises(SystemExit):
        match_cli.build_parser().parse_args([option, "x"])

    assert "unrecognized arguments" in capsys.readouterr().err
