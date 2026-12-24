"""The ulcc matching run over the exits run's tables, and the command that wraps it."""

import json
from dataclasses import asdict

import pandas as pd
import pytest

from airline_research.cleaning.output import write_table
from airline_research.cli import main
from airline_research.cli.topics import model_ulcc_matching
from airline_research.models.ulcc import run as exits_run
from airline_research.models.ulcc import run_ulcc_exit_model
from airline_research.models.ulcc.matching import run, run_ulcc_matching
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


def match(*options):
    main(["model", "--only", "ulcc_matching", *options])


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
    match()
    assert len(read_table("ulcc", "matched_control_pairs", base_dir=models)) == 1
    capsys.readouterr()

    options = ["--controls-per-treated", "2", "--min-pre-departures", "1"]
    match(*options)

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

    match(*options)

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

    with pytest.raises(SystemExit) as error:
        match()

    message = str(error.value.code)
    assert message.startswith("FileNotFoundError: ")
    assert str(models / "ulcc" / f"{missing}.parquet") in message
    assert "uv run airline-research model --only ulcc_exits" in message
    assert set((models / "ulcc").iterdir()) == before


@pytest.mark.parametrize("options", [["--max-control-reuse", "1"], ["--balance-tolerance", "0.05"]])
def test_command_rejects_constraints_prospective_matching_ignores(tmp_path, monkeypatch, options):
    models = write_exits(tmp_path, ["ATL-ORD", "BOS-DEN"])
    monkeypatch.setattr(run, "models_dir", lambda: models)
    before = set((models / "ulcc").iterdir())

    with pytest.raises(SystemExit) as error:
        match(*options)

    assert f"{options[0]} applies only with --no-prospective-controls" in str(error.value.code)
    assert set((models / "ulcc").iterdir()) == before


@pytest.mark.parametrize("option", ["--input-dir", "--output-dir"])
def test_command_rejects_folder_options(option, capsys):
    with pytest.raises(SystemExit):
        match(option, "x")

    assert "unrecognized arguments" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("pre_flag", "post_flag"),
    [("--pre-event-quarters", "--post-event-quarters"), ("--pre-periods", "--post-periods")],
)
def test_command_hands_every_option_to_the_matching_run(tmp_path, monkeypatch, pre_flag, post_flag):
    diagnostics = tmp_path / "matching_diagnostics.json"
    diagnostics.write_text("{}")
    calls = []

    def record(**kwargs):
        calls.append(kwargs)
        return {"diagnostics": diagnostics}

    monkeypatch.setattr(model_ulcc_matching, "run_ulcc_matching", record)

    match(
        *("--no-prospective-controls", "--require-full-sample-presence"),
        *("--controls-per-treated", "1", pre_flag, "2", post_flag, "3"),
        *("--max-distance", "1.5", "--balance-tolerance", "0.2", "--max-control-reuse", "4"),
        *("--min-pre-quarters", "6", "--min-post-quarters", "7"),
        *("--min-pre-active-quarters", "3", "--min-pre-departures", "9.5"),
        *("--max-gap-quarters", "1", "--require-other-service-quarters", "2"),
    )

    (call,) = calls
    assert asdict(call["rules"]) == {
        "min_pre_quarters": 6,
        "min_post_quarters": 7,
        "min_pre_departures": 9.5,
        "min_pre_active_quarters": 3,
        "max_gap_quarters": 1,
        "require_other_service_quarters": 2,
    }
    assert asdict(call["settings"]) == {
        "controls_per_treated": 1,
        "pre_event_quarters": 2,
        "post_event_quarters": 3,
        "max_distance": 1.5,
        "balance_tolerance": 0.2,
        "max_control_reuse": 4,
        "require_full_sample_presence": True,
        "require_same_carrier": True,
    }
