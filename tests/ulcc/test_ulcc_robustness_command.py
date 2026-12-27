"""``airline-research robustness`` over the exits and matching runs' tables."""

import json

import numpy as np
import pandas as pd
import pytest

from airline_research.cleaning.output import write_table
from airline_research.cli import main
from airline_research.models.ulcc import run_ulcc_exit_model
from airline_research.models.ulcc.event_study import DEFAULT_OUTCOMES
from airline_research.models.ulcc.matching import (
    MatchSettings,
    ProspectiveMatchSettings,
    run_ulcc_matching,
)
from airline_research.robustness import run_all as robustness_run_all
from airline_research.util import paths
from airline_research.util.parquet_tables import read_table

QUARTERS = pd.period_range("2019Q1", "2021Q2", freq="Q")
TREATED = ("ATL-ORD", "BOS-DEN", "LAX-SEA", "MIA-PHX")
CONTROLS = ("DFW-JFK", "DTW-LAS", "IAH-SFO", "MCO-MSP", "BWI-SLC", "CLT-PDX")
SPILLOVER_OUTCOMES = (
    "log1p_spillover_t100_passengers",
    "log1p_spillover_departures",
    "log1p_spillover_seats",
    "log_spillover_average_fare",
)
TABLES = (
    "event_study_coefficients",
    "parallel_trends_joint_tests",
    "drop_event_period_comparison",
    *(f"specification_stability/specification_stability_{outcome}" for outcome in DEFAULT_OUTCOMES),
    "specification_stability/specification_stability_summary",
    "spillover_event_study_panel",
    "spillover_event_study_coefficients",
    "spillover_parallel_trends_tests",
    "spillover_post_effects",
)
PLOTS = (
    *(f"event_study_{outcome}" for outcome in DEFAULT_OUTCOMES),
    *(f"specification_stability/specification_stability_{outcome}" for outcome in DEFAULT_OUTCOMES),
    *(f"spillover_event_study_{outcome}" for outcome in SPILLOVER_OUTCOMES),
)


@pytest.fixture
def models(tmp_path, monkeypatch):
    """Run the exits and matching stages on markets NK leaves or keeps serving.

    Every treated market has a neighbor route from each of its airports, so that spillover
    has traffic to measure once the market's own traffic is taken out.
    """
    random = np.random.default_rng(0)
    neighbors = tuple(f"{code}-ZZZ" for market in TREATED + CONTROLS for code in market.split("-"))
    segments, fares = [], []
    for market in TREATED + CONTROLS + neighbors:
        origin, destination = market.split("-")
        keys = {"market": market, "airport_1": origin, "airport_2": destination}
        for index, quarter in enumerate(QUARTERS):
            fares.append(
                {
                    **keys,
                    "quarter": quarter,
                    "average_fare": float(random.uniform(90, 110)),
                    "sampled_passengers": float(random.integers(50, 100)),
                }
            )
            for carrier in ("DL", "NK"):
                leaves = carrier == "NK" and market in TREATED
                if (leaves and index >= 4) or (carrier == "NK" and market in neighbors):
                    continue
                segments.append(
                    {
                        **keys,
                        "carrier": carrier,
                        "quarter": quarter,
                        "departures": float(random.integers(15, 25)),
                        "seats": float(random.integers(900, 1100)),
                        "passengers": float(random.integers(700, 900)),
                        "distance": 600.0,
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
    folder = tmp_path / "models"
    run_ulcc_exit_model(cleaned_base_dir=tmp_path / "cleaned", base_dir=folder)
    run_ulcc_matching(settings=MatchSettings(balance_tolerance=None), base_dir=folder)
    monkeypatch.setattr(robustness_run_all, "models_dir", lambda: folder)
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)
    return folder


def files_under(*folders):
    """Each result file's bytes, leaving the run manifest out."""
    return {
        path: path.read_bytes()
        for folder in folders
        for path in folder.rglob("*")
        if path.is_file() and path.name != "run_manifest.json"
    }


def read_manifest(models):
    path = models / "ulcc" / "robustness_checks" / "run_manifest.json"
    return json.loads(path.read_text())


def read_check_table(models, name):
    return read_table("robustness_checks", name, base_dir=models / "ulcc")


def test_writes_tables_under_models_and_figures_under_outputs(models, tmp_path, capsys):
    before = set((models / "ulcc").iterdir())

    main(["robustness"])

    output = models / "ulcc" / "robustness_checks"
    figures = tmp_path / "outputs" / "ulcc" / "robustness_checks"
    tables = {output / f"{name}.parquet" for name in TABLES}
    plots = {figures / f"{name}.png" for name in PLOTS}
    expected = tables | plots
    written = {path for path in output.rglob("*") if path.is_file()}
    assert written == tables | {output / "run_manifest.json"}
    assert {path for path in figures.rglob("*") if path.is_file()} == plots
    assert set((models / "ulcc").iterdir()) - before == {output}
    manifest = read_manifest(models)
    assert sorted(manifest["files"]) == sorted(map(str, expected))
    assert json.dumps(manifest, indent=2, sort_keys=True) in capsys.readouterr().err
    coefficients = read_check_table(models, "event_study_coefficients")
    assert sorted(set(coefficients["event_time"])) == list(range(-4, 5))
    spillover = read_check_table(models, "spillover_event_study_panel")
    assert set(spillover["quarter"]) <= set(QUARTERS)
    assert manifest["prospective_controls"] is False


def test_only_applies_the_outcomes_and_event_window(models):
    main(
        [
            "robustness",
            "--only",
            "event-study",
            "--outcomes",
            "log_average_fare",
            "--min-event-time",
            "-3",
            "--max-event-time=2",
            "--reference-period",
            "-2",
        ]
    )

    manifest = read_manifest(models)
    assert manifest["checks"] == ["event-study"]
    assert manifest["outcomes"] == ["log_average_fare"]
    assert manifest["event_study_settings"] == {
        "min_event_time": -3,
        "max_event_time": 2,
        "reference_period": -2,
    }
    coefficients = read_check_table(models, "event_study_coefficients")
    assert list(coefficients["event_time"]) == list(range(-3, 3))
    assert list(coefficients.loc[coefficients["reference_period"], "event_time"]) == [-2]


def test_only_applies_the_spillover_outcomes(models, tmp_path):
    outcomes = ["log1p_spillover_seats", "log_spillover_average_fare"]

    main(["robustness", "--only", "spillover", "--spillover-outcomes", *outcomes])

    assert read_manifest(models)["spillover_outcomes"] == outcomes
    figures = tmp_path / "outputs" / "ulcc" / "robustness_checks"
    assert {path.name for path in figures.rglob("*.png")} == {
        f"spillover_event_study_{outcome}.png" for outcome in outcomes
    }


@pytest.mark.parametrize(
    "option",
    [
        ["--outcomes", "log_average_fare"],
        ["--spillover-outcomes", "log_spillover_average_fare"],
        ["--min-event-time", "-4"],
        ["--max-event-time=4"],
        ["--reference-period", "-1"],
    ],
)
def test_rejects_a_check_option_without_only(models, option, capsys):
    with pytest.raises(SystemExit) as error:
        main(["robustness", *option])

    assert error.value.code == 2
    flag = option[0].split("=")[0]
    assert f"{flag} needs --only" in capsys.readouterr().err
    assert not (models / "ulcc" / "robustness_checks").exists()


def test_manifest_records_a_prospective_match(models):
    run_ulcc_matching(
        settings=ProspectiveMatchSettings(balance_tolerance=None, max_control_reuse=None),
        base_dir=models,
    )

    main(["robustness", "--only", "drop-event"])

    assert read_manifest(models)["prospective_controls"] is True


STACKED_CHECKS = {"parallel-trends", "event-study", "drop-event", "specification-stability"}


@pytest.mark.parametrize(
    ("only", "table", "topic", "failed", "spillover_written"),
    [
        (
            "event-study",
            "stacked_event_study_panel",
            "ulcc_matching",
            {"event-study"},
            set(),
        ),
        (None, "stacked_event_study_panel", "ulcc_matching", STACKED_CHECKS, {True}),
        (None, "matched_control_pairs", "ulcc_matching", {"spillover"}, {False}),
        (None, "market_quarter_panel", "ulcc_exits", {"spillover"}, {False}),
    ],
)
def test_missing_table_fails_only_the_checks_that_need_it(
    models, tmp_path, capsys, only, table, topic, failed, spillover_written
):
    missing = models / "ulcc" / f"{table}.parquet"
    missing.unlink()

    with pytest.raises(SystemExit) as error:
        main(["robustness", *([] if only is None else ["--only", only])])

    # A message as the exit code is printed to stderr and exits with status 1.
    message = str(error.value.code)
    assert message.startswith("RobustnessError: Checks failed for ")
    assert "\n" not in message
    output = models / "ulcc" / "robustness_checks"
    figures = tmp_path / "outputs" / "ulcc" / "robustness_checks"
    manifest = read_manifest(models)
    assert set(manifest["failed_checks"]) == failed
    for cause in manifest["failed_checks"].values():
        assert cause.startswith("FileNotFoundError: ")
        assert str(missing) in cause
        assert f"uv run airline-research model --only {topic}" in cause
    written = files_under(output, figures)
    assert sorted(manifest["files"]) == sorted(map(str, written))
    # Whether each written file belongs to spillover: the checks left standing wrote files.
    assert {path.name.startswith("spillover") for path in written} == spillover_written
    for name in failed:
        assert name in message
    assert f"uv run airline-research model --only {topic}" in message
    err = capsys.readouterr().err
    logged = json.dumps(manifest, indent=2, sort_keys=True)
    assert logged in err
    # The message is the only report of the failure besides the logged manifest.
    rest = err.replace(logged, "")
    assert "Traceback" not in rest
    assert "Error" not in rest


def test_debug_shows_the_traceback_of_a_failed_check(models):
    (models / "ulcc" / "matched_control_pairs.parquet").unlink()

    with pytest.raises(robustness_run_all.RobustnessError) as error:
        main(["robustness", "--only", "spillover", "--debug"])

    group = error.value.__cause__
    assert isinstance(group, ExceptionGroup)
    assert group.exceptions[0].__traceback__ is not None


def test_failed_check_keeps_its_earlier_files(models, tmp_path):
    output = models / "ulcc" / "robustness_checks"
    figures = tmp_path / "outputs" / "ulcc" / "robustness_checks"
    main(["robustness"])
    assert read_manifest(models)["failed_checks"] == {}
    earlier = files_under(output, figures)
    spillover = {path for path in earlier if path.name.startswith("spillover")}
    (models / "ulcc" / "matched_control_pairs.parquet").unlink()

    with pytest.raises(SystemExit):
        main(["robustness"])

    later = files_under(output, figures)
    assert later.keys() == earlier.keys()
    assert {path: later[path] for path in spillover} == {path: earlier[path] for path in spillover}
    manifest = read_manifest(models)
    assert sorted(manifest["files"]) == sorted(map(str, earlier.keys() - spillover))


@pytest.mark.parametrize(
    "option", ["--stacked-panel", "--matched-pairs", "--market-panel", "--output-dir"]
)
def test_rejects_file_and_folder_options(option, capsys):
    with pytest.raises(SystemExit):
        main(["robustness", "--only", "event-study", option, "x"])

    assert "unrecognized arguments" in capsys.readouterr().err
