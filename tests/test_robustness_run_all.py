"""The robustness run_all runs every check, or the one named, and carries on past a failure."""

import json

import pytest
from ulcc import test_ulcc_robustness_command as command

from airline_research.cli import main
from airline_research.models.ulcc.event_study import DEFAULT_OUTCOMES
from airline_research.robustness import run_all as run_all_module
from airline_research.robustness.run_all import RobustnessError, run_all
from airline_research.robustness.ulcc import record
from airline_research.util import log

CHECKS = {
    "parallel-trends",
    "event-study",
    "spillover",
    "drop-event",
    "specification-stability",
}
# The synthetic exits and matching tables the robustness command's tests run over.
models = command.models


def read_manifest(models):
    path = models / "ulcc" / "robustness_checks" / "run_manifest.json"
    return json.loads(path.read_text())


def records(path):
    """The records of the log file at ``path``."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_runs_every_check_with_the_default_settings(models, tmp_path, capsys):
    main(["robustness"])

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
    assert json.dumps(manifest, indent=2, sort_keys=True) in capsys.readouterr().err


def test_only_runs_one_check_and_the_manifest_describes_that_run(models):
    run_all()

    main(["robustness", "--only", "drop-event"])

    manifest = read_manifest(models)
    table = models / "ulcc" / "robustness_checks" / "drop_event_period_comparison.parquet"
    assert manifest["checks"] == ["drop-event"]
    assert manifest["files"] == [str(table)]
    assert manifest["failed_checks"] == {}


def test_the_thesis_checks_run_only_when_named(models, monkeypatch, capsys):
    calls = []

    def thesis_checks():
        calls.append("thesis")
        return {"event_study": models / "event_study.parquet"}

    monkeypatch.setattr(run_all_module, "run_thesis_construction_checks", thesis_checks)
    path = log.configure()

    main(["robustness"])
    assert calls == []
    assert set(read_manifest(models)["checks"]) == CHECKS
    capsys.readouterr()

    main(["robustness", "--only", "thesis_construction"])

    assert calls == ["thesis"]
    assert capsys.readouterr().out == ""
    written = [entry for entry in records(path) if "files" in entry][-1]
    assert (written["service"], written["service_type"], written["msg"], written["files"]) == (
        "robustness",
        "thesis_construction",
        "1 files written",
        1,
    )
    with pytest.raises(ValueError, match="takes no settings"):
        run_all("thesis_construction", min_event_time=-2)


def test_error_carries_each_failed_checks_exception_and_traceback(models):
    (models / "ulcc" / "matched_control_pairs.parquet").unlink()
    path = log.configure()

    with pytest.raises(RobustnessError) as error:
        run_all("spillover")

    [failure] = [entry for entry in records(path) if "traceback" in entry]
    assert (failure["level"], failure["service"], failure["service_type"]) == (
        "DEBUG",
        "robustness",
        "spillover",
    )
    assert failure["error_type"] == "FileNotFoundError"

    group = error.value.__cause__
    assert isinstance(group, ExceptionGroup)
    [cause] = group.exceptions
    assert isinstance(cause, FileNotFoundError)
    assert cause.__traceback__ is not None


def test_run_stopped_midway_leaves_no_earlier_manifest(models, monkeypatch):
    run_all("drop-event")

    def stop(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(record, "estimate_drop_event_period", stop)
    with pytest.raises(KeyboardInterrupt):
        run_all("drop-event")

    assert not (models / "ulcc" / "robustness_checks" / "run_manifest.json").exists()


@pytest.mark.parametrize("name", ["all", "placebo"])
def test_only_accepts_the_listed_check_names(name, capsys):
    with pytest.raises(ValueError, match="Unknown check"):
        run_all(name)
    with pytest.raises(SystemExit):
        main(["robustness", "--only", name])

    assert "invalid choice" in capsys.readouterr().err


def test_the_log_counts_the_files_a_check_wrote(models):
    path = log.configure()

    manifest = run_all("drop-event")

    [written] = [entry for entry in records(path) if "files" in entry]
    assert (written["service"], written["service_type"], written["files"]) == (
        "robustness",
        "drop-event",
        len(manifest["files"]),
    )
