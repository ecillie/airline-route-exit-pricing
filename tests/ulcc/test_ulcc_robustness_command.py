"""The ulcc robustness command over the exits and matching runs' tables."""

import json

import numpy as np
import pandas as pd
import pytest

from airline_research.cleaning.output import write_table
from airline_research.models.ulcc import run_ulcc_exit_model
from airline_research.models.ulcc.matching import (
    MatchSettings,
    ProspectiveMatchSettings,
    run_ulcc_matching,
)
from airline_research.robustness.ulcc import cli as robustness_cli
from airline_research.util import paths
from airline_research.util.parquet_tables import read_table

QUARTERS = pd.period_range("2019Q1", "2021Q2", freq="Q")
TREATED = ("ATL-ORD", "BOS-DEN", "LAX-SEA", "MIA-PHX")
CONTROLS = ("DFW-JFK", "DTW-LAS", "IAH-SFO", "MCO-MSP", "BWI-SLC", "CLT-PDX")
TABLES = (
    "event_study_coefficients",
    "parallel_trends_joint_tests",
    "drop_event_period_comparison",
    "specification_stability/specification_stability_log_average_fare",
    "specification_stability/specification_stability_summary",
    "spillover_event_study_panel",
    "spillover_event_study_coefficients",
    "spillover_parallel_trends_tests",
    "spillover_post_effects",
)
PLOTS = (
    "event_study_log_average_fare",
    "specification_stability/specification_stability_log_average_fare",
    "spillover_event_study_log_spillover_average_fare",
)
OPTIONS = ["--outcomes", "log_average_fare", "--spillover-outcomes", "log_spillover_average_fare"]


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
    monkeypatch.setattr(robustness_cli, "models_dir", lambda: folder)
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)
    return folder


def test_writes_tables_under_models_and_figures_under_outputs(models, tmp_path, capsys):
    before = set((models / "ulcc").iterdir())

    assert robustness_cli.main(["--checks", "all", *OPTIONS]) == 0

    output = models / "ulcc" / "robustness_checks"
    figures = tmp_path / "outputs" / "ulcc" / "robustness_checks"
    tables = {output / f"{name}.parquet" for name in TABLES}
    plots = {figures / f"{name}.png" for name in PLOTS}
    expected = tables | plots
    written = {path for path in output.rglob("*") if path.is_file()}
    assert written == tables | {output / "run_manifest.json"}
    assert {path for path in figures.rglob("*") if path.is_file()} == plots
    assert set((models / "ulcc").iterdir()) - before == {output}
    manifest = json.loads((output / "run_manifest.json").read_text())
    assert sorted(manifest["files"]) == sorted(map(str, expected))
    assert json.loads(capsys.readouterr().out) == manifest
    coefficients = read_table(
        "robustness_checks", "event_study_coefficients", base_dir=output.parent
    )
    assert list(coefficients["event_time"]) == list(range(-4, 5))
    spillover = read_table(
        "robustness_checks", "spillover_event_study_panel", base_dir=output.parent
    )
    assert set(spillover["quarter"]) <= set(QUARTERS)
    assert manifest["prospective_controls"] is False


def test_manifest_records_a_prospective_match(models):
    run_ulcc_matching(
        settings=ProspectiveMatchSettings(balance_tolerance=None, max_control_reuse=None),
        base_dir=models,
    )

    assert robustness_cli.main(["--checks", "drop-event", *OPTIONS]) == 0

    path = models / "ulcc" / "robustness_checks" / "run_manifest.json"
    assert json.loads(path.read_text())["prospective_controls"] is True


def files_under(*folders):
    """Each result file's bytes, leaving the run manifest out."""
    return {
        path: path.read_bytes()
        for folder in folders
        for path in folder.rglob("*")
        if path.is_file() and path.name != "run_manifest.json"
    }


STACKED_CHECKS = {"parallel-trends", "event-study", "drop-event", "specification-stability"}


@pytest.mark.parametrize(
    ("checks", "table", "command", "failed", "spillover_written"),
    [
        (
            ["event-study"],
            "stacked_event_study_panel",
            "match_ulcc_controls.py",
            {"event-study"},
            set(),
        ),
        (["all"], "stacked_event_study_panel", "match_ulcc_controls.py", STACKED_CHECKS, {True}),
        (["all"], "matched_control_pairs", "match_ulcc_controls.py", {"spillover"}, {False}),
        (["all"], "market_quarter_panel", "expand_ulcc_dataset.py", {"spillover"}, {False}),
    ],
)
def test_missing_table_fails_only_the_checks_that_need_it(
    models, tmp_path, capsys, checks, table, command, failed, spillover_written
):
    missing = models / "ulcc" / f"{table}.parquet"
    missing.unlink()

    assert robustness_cli.main(["--checks", *checks, *OPTIONS]) == 2

    output = models / "ulcc" / "robustness_checks"
    figures = tmp_path / "outputs" / "ulcc" / "robustness_checks"
    manifest = json.loads((output / "run_manifest.json").read_text())
    assert set(manifest["failed_checks"]) == failed
    for cause in manifest["failed_checks"].values():
        assert cause.startswith("FileNotFoundError: ")
        assert str(missing) in cause
        assert f"uv run python {command}" in cause
    written = files_under(output, figures)
    assert sorted(manifest["files"]) == sorted(map(str, written))
    # Whether each written file belongs to spillover: the checks left standing wrote files.
    assert {path.name.startswith("spillover") for path in written} == spillover_written
    captured = capsys.readouterr()
    assert json.loads(captured.out) == manifest
    for name in failed:
        assert name in captured.err
    assert f"uv run python {command}" in captured.err
    assert "Traceback" not in captured.err


def test_failed_check_keeps_its_earlier_files(models, tmp_path, capsys):
    output = models / "ulcc" / "robustness_checks"
    figures = tmp_path / "outputs" / "ulcc" / "robustness_checks"
    assert robustness_cli.main(["--checks", "all", *OPTIONS]) == 0
    assert json.loads((output / "run_manifest.json").read_text())["failed_checks"] == {}
    assert "error:" not in capsys.readouterr().err
    earlier = files_under(output, figures)
    spillover = {path for path in earlier if path.name.startswith("spillover")}
    (models / "ulcc" / "matched_control_pairs.parquet").unlink()

    assert robustness_cli.main(["--checks", "all", *OPTIONS]) == 2

    later = files_under(output, figures)
    assert later.keys() == earlier.keys()
    assert {path: later[path] for path in spillover} == {path: earlier[path] for path in spillover}
    manifest = json.loads((output / "run_manifest.json").read_text())
    assert sorted(manifest["files"]) == sorted(map(str, earlier.keys() - spillover))


@pytest.mark.parametrize(
    "option", ["--stacked-panel", "--matched-pairs", "--market-panel", "--output-dir"]
)
def test_rejects_file_and_folder_options(option, capsys):
    with pytest.raises(SystemExit):
        robustness_cli.build_parser().parse_args(["--checks", "all", option, "x"])

    assert "unrecognized arguments" in capsys.readouterr().err
