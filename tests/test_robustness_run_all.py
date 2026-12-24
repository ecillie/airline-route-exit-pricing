"""The robustness run_all runs every check, or the one named, and carries on past a failure."""

import json

import pytest
from ulcc import test_ulcc_robustness_command as command

from airline_research.models.ulcc.event_study import DEFAULT_OUTCOMES
from airline_research.robustness import run_all as robustness_run_all
from airline_research.robustness.run_all import RobustnessError, main, run_all
from airline_research.robustness.ulcc import cli

CHECKS = {
    "parallel-trends",
    "event-study",
    "spillover",
    "drop-event",
    "specification-stability",
}
# The synthetic exits and matching tables the robustness command's tests run over.
exits_and_matching = command.models


@pytest.fixture
def models(exits_and_matching, monkeypatch):
    monkeypatch.setattr(robustness_run_all, "models_dir", lambda: exits_and_matching)
    return exits_and_matching


def read_manifest(models):
    path = models / "ulcc" / "robustness_checks" / "run_manifest.json"
    return json.loads(path.read_text())


def test_runs_every_check_with_the_default_settings(models, tmp_path, capsys):
    main([])

    manifest = read_manifest(models)
    assert set(manifest["checks"]) == CHECKS
    assert manifest["failed_checks"] == {}
    assert manifest["outcomes"] == list(DEFAULT_OUTCOMES)
    assert manifest["spillover_outcomes"] == [
        "log1p_spillover_t100_passengers",
        "log1p_spillover_departures",
        "log1p_spillover_seats",
        "log_spillover_average_fare",
    ]
    assert manifest["event_study_settings"] == {
        "min_event_time": -4,
        "max_event_time": 4,
        "reference_period": -1,
    }
    output = models / "ulcc" / "robustness_checks"
    written = command.files_under(output, tmp_path / "outputs" / "ulcc" / "robustness_checks")
    assert sorted(manifest["files"]) == sorted(map(str, written))
    assert json.loads(capsys.readouterr().out) == manifest


def test_only_runs_one_check_and_the_manifest_describes_that_run(models):
    run_all()

    main(["--only", "drop-event"])

    manifest = read_manifest(models)
    table = models / "ulcc" / "robustness_checks" / "drop_event_period_comparison.parquet"
    assert manifest["checks"] == ["drop-event"]
    assert manifest["files"] == [str(table)]
    assert manifest["failed_checks"] == {}


def test_failed_check_exits_with_its_name_after_the_others_have_run(models, capsys):
    (models / "ulcc" / "matched_control_pairs.parquet").unlink()

    with pytest.raises(SystemExit) as error:
        main([])

    # A message as the exit code is printed to stderr and exits with status 1.
    assert str(error.value.code).startswith("Checks failed for spillover (FileNotFoundError: ")
    assert isinstance(error.value.__context__, RobustnessError)
    assert error.value.__suppress_context__
    manifest = read_manifest(models)
    assert list(manifest["failed_checks"]) == ["spillover"]
    output = models / "ulcc" / "robustness_checks"
    for table in (
        "parallel_trends_joint_tests",
        "event_study_coefficients",
        "drop_event_period_comparison",
        "specification_stability/specification_stability_summary",
    ):
        assert str(output / f"{table}.parquet") in manifest["files"]
    assert "Traceback" not in capsys.readouterr().err


def test_error_carries_each_failed_checks_exception_and_traceback(models):
    (models / "ulcc" / "matched_control_pairs.parquet").unlink()

    with pytest.raises(RobustnessError) as error:
        run_all("spillover")

    group = error.value.__cause__
    assert isinstance(group, ExceptionGroup)
    [cause] = group.exceptions
    assert isinstance(cause, FileNotFoundError)
    assert cause.__traceback__ is not None


def test_run_stopped_midway_leaves_no_earlier_manifest(models, monkeypatch):
    run_all("drop-event")

    def stop(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "estimate_drop_event_period", stop)
    with pytest.raises(KeyboardInterrupt):
        run_all("drop-event")

    assert not (models / "ulcc" / "robustness_checks" / "run_manifest.json").exists()


@pytest.mark.parametrize("name", ["all", "placebo"])
def test_only_accepts_the_five_check_names(name, capsys):
    with pytest.raises(ValueError, match="Unknown check"):
        run_all(name)
    with pytest.raises(SystemExit):
        main(["--only", name])

    assert "invalid choice" in capsys.readouterr().err
