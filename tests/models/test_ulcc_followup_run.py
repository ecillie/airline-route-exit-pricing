"""The ulcc follow-up run over the matching run's tables, and the command that wraps it."""

import json

import pandas as pd
import pytest

from airline_research.cleaning.output import write_table
from airline_research.cli import main
from airline_research.models.ulcc import run_ulcc_exit_model
from airline_research.models.ulcc.followup import FollowupSettings, run, run_ulcc_followup
from airline_research.models.ulcc.matching import (
    MatchSettings,
    ProspectiveMatchSettings,
    run_ulcc_matching,
)
from airline_research.models.ulcc.matching import run as matching_run
from airline_research.util.parquet_tables import read_table

QUARTERS = pd.period_range("2019Q1", "2021Q2", freq="Q")
TABLES = (
    "preselected_controls",
    "covariate_balance",
    "control_censoring",
    "cell_audit",
    "event_time_counts",
    "event_study_coefficients",
    "parallel_trends_joint_tests",
    "drop_event_period_comparison",
    "complete_cells_log_average_fare",
    "complete_cells_log1p_t100_passengers",
    "complete_cells_log1p_departures",
)
TREATED = ("ATL-ORD", "ATL-MIA", "ATL-DFW")
CONTROLS = ("BOS-DEN", "LAX-SEA", "JFK-SFO", "PHX-LAS", "IAH-MSP", "DTW-CLT")
MATCHING_COMMAND = "`uv run airline-research model --only ulcc_matching`"
COMMAND = ["model", "--only", "ulcc_followup"]


def write_exits(tmp_path):
    """Run the exits stage on markets DL always serves; NK leaves each ATL market once."""
    segments, fares = [], []
    for number, market in enumerate((*TREATED, *CONTROLS)):
        origin, destination = market.split("-")
        keys = {"market": market, "airport_1": origin, "airport_2": destination}
        for index, quarter in enumerate(QUARTERS):
            wiggle = (number * 7 + index * 3) % 11
            fares.append({**keys, "quarter": quarter, "average_fare": 100.0 + wiggle})
            for carrier in ("DL", "NK"):
                if carrier == "NK" and market in TREATED and index >= 4 + TREATED.index(market) % 2:
                    continue
                segments.append(
                    {
                        **keys,
                        "carrier": carrier,
                        "quarter": quarter,
                        "departures": 20.0 + wiggle,
                        "seats": 400.0 + 10 * wiggle,
                        "passengers": 300.0 + 5 * wiggle + number,
                        "distance": 600.0 + number,
                        "arr_delay_total": 0.0,
                        "cancellations": 0.0,
                        "active": True,
                    }
                )
    for table, rows in (
        ("t100_carrier_market_quarters", segments),
        ("db1b_market_quarters", fares),
    ):
        write_table(pd.DataFrame(rows), "ulcc", table, base_dir=tmp_path / "cleaned")
    models = tmp_path / "models"
    run_ulcc_exit_model(cleaned_base_dir=tmp_path / "cleaned", base_dir=models)
    return models


def write_matching(tmp_path, design=ProspectiveMatchSettings):
    models = write_exits(tmp_path)
    run_ulcc_matching(
        settings=design(controls_per_treated=2, balance_tolerance=None, max_control_reuse=None),
        base_dir=models,
    )
    return models


def test_writes_every_table_and_the_diagnostics_without_csv(tmp_path, monkeypatch):
    models = write_matching(tmp_path)
    monkeypatch.setattr(run, "models_dir", lambda: models)

    paths = run_ulcc_followup()

    output = models / "ulcc" / "followup"
    expected = {name: output / f"{name}.parquet" for name in TABLES}
    expected["diagnostics"] = output / "diagnostics.json"
    assert paths == expected
    assert set(output.iterdir()) == set(expected.values())
    assert not list(models.rglob("*.csv"))
    summary = json.loads(paths["diagnostics"].read_text())
    assert summary["selected_events"] == len(TREATED)
    cells = read_table("ulcc/followup", "complete_cells_log_average_fare", base_dir=models)
    assert len(cells) == 2 * 9 * len(TREATED)
    assert cells["quarter"].dtype == pd.PeriodDtype("Q")


def test_command_passes_its_settings_replaces_results_and_prints(tmp_path, monkeypatch, capsys):
    models = write_matching(tmp_path)
    monkeypatch.setattr(run, "models_dir", lambda: models)
    main(COMMAND)
    capsys.readouterr()

    options = [
        "--distance-penalty",
        "0.2",
        "--concentration-penalty",
        "0.3",
        "--candidate-count",
        "4",
        "--control-count",
        "1",
        "--running-penalty",
        "3",
        "--censor-after-inactive-quarters",
        "2",
        "--censor-mode",
        "complete-set",
        "--disable-sequential-calibration",
    ]
    main([*COMMAND, *options])

    chosen = read_table("ulcc/followup", "preselected_controls", base_dir=models)
    assert len(chosen) == len(TREATED)
    text = (models / "ulcc" / "followup" / "diagnostics.json").read_text()
    settings = json.loads(text)["options"]
    assert settings["distance_penalty"] == 0.2
    assert settings["concentration_penalty"] == 0.3
    assert settings["candidate_count"] == 4
    assert settings["control_count"] == 1
    assert settings["running_penalty"] == 3.0
    assert settings["censor_after_inactive_quarters"] == 2
    assert settings["censor_mode"] == "complete-set"
    assert settings["sequential_calibration"] is False
    assert capsys.readouterr().out == text


def test_follows_a_match_run_with_no_options(tmp_path, monkeypatch):
    models = write_exits(tmp_path)
    monkeypatch.setattr(matching_run, "models_dir", lambda: models)
    monkeypatch.setattr(run, "models_dir", lambda: models)

    main(["model", "--only", "ulcc_matching"])
    main(COMMAND)

    assert (models / "ulcc" / "followup" / "diagnostics.json").is_file()


def test_refuses_a_match_run_without_prospective_controls(tmp_path, monkeypatch, capsys):
    models = write_exits(tmp_path)
    monkeypatch.setattr(matching_run, "models_dir", lambda: models)
    monkeypatch.setattr(run, "models_dir", lambda: models)
    # Global balance is infeasible on these few markets.
    options = ["--no-prospective-controls", "--disable-global-balance"]
    main(["model", "--only", "ulcc_matching", *options])

    with pytest.raises(SystemExit, match="did not use prospective controls"):
        main(COMMAND)


@pytest.mark.parametrize(
    ("missing", "command"),
    [
        ("market_quarter_panel", "uv run airline-research model --only ulcc_exits"),
        ("matching_features", MATCHING_COMMAND),
        ("matched_control_pairs", MATCHING_COMMAND),
    ],
)
def test_command_before_an_earlier_stage_says_what_to_run(tmp_path, monkeypatch, missing, command):
    models = write_matching(tmp_path)
    (models / "ulcc" / f"{missing}.parquet").unlink()
    monkeypatch.setattr(run, "models_dir", lambda: models)

    with pytest.raises(SystemExit) as raised:
        main(COMMAND)

    message = str(raised.value)
    assert str(models / "ulcc" / f"{missing}.parquet") in message
    assert command in message
    assert not (models / "ulcc" / "followup").exists()


@pytest.mark.parametrize(
    ("diagnostics_removed", "reason"),
    [(False, "did not use prospective controls"), (True, "are missing")],
)
def test_command_without_a_prospective_match_says_what_to_run(
    tmp_path, monkeypatch, diagnostics_removed, reason
):
    models = write_matching(tmp_path, design=MatchSettings)
    if diagnostics_removed:
        (models / "ulcc" / "matching_diagnostics.json").unlink()
    monkeypatch.setattr(run, "models_dir", lambda: models)

    with pytest.raises(SystemExit) as raised:
        main(COMMAND)

    message = str(raised.value)
    assert reason in message
    assert MATCHING_COMMAND in message
    assert not (models / "ulcc" / "followup").exists()


@pytest.mark.parametrize(
    "settings",
    [
        FollowupSettings(control_count=0),
        FollowupSettings(censor_after_inactive_quarters=3),
        FollowupSettings(running_penalty=-1.0),
    ],
)
def test_rejects_settings_out_of_range(tmp_path, settings):
    with pytest.raises(ValueError, match="must|requires"):
        run_ulcc_followup(settings=settings, base_dir=tmp_path)

    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("option", ["--input-dir", "--risk-set-dir", "--output-dir"])
def test_command_rejects_folder_options(option, capsys):
    with pytest.raises(SystemExit):
        main([*COMMAND, option, "x"])

    assert "unrecognized arguments" in capsys.readouterr().err
