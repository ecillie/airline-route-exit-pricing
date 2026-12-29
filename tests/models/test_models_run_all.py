"""run_all and `airline-research model` run the models and skip what a failure feeds."""

import json
from pathlib import Path
from unittest.mock import create_autospec

import pytest
from test_ulcc_followup_run import write_exits

from airline_research.cli import main
from airline_research.models import run_all as run_module
from airline_research.models.run_all import ModelError, run_all
from airline_research.util import log

# Each run's name and the function it calls, in the order they run.
FUNCTIONS = {
    "route_exits": "run_exit_model",
    "business_model": "run_scoring_model",
    "ulcc_exits": "run_ulcc_exit_model",
    "ulcc_matching": "run_ulcc_matching",
    "ulcc_followup": "run_ulcc_followup",
    "ulcc_thesis_adaptation": "run_ulcc_thesis_adaptation",
}
RUNS = list(FUNCTIONS)
READS_CLEANED = ("route_exits", "business_model", "ulcc_exits")


@pytest.fixture
def calls():
    """The runs made so far, in order, with the arguments each was given."""
    return []


@pytest.fixture
def errors():
    """Runs named here raise their exception instead of returning paths."""
    return {}


@pytest.fixture
def runners(monkeypatch, calls, errors):
    """Replace each run function with one that keeps its signature and touches no data."""
    for run, function in FUNCTIONS.items():

        def fake(run=run, **kwargs):
            calls.append((run, kwargs))
            if run in errors:
                raise errors[run]
            return {"table": Path(run, "table.parquet")}

        spec = create_autospec(getattr(run_module, function))
        spec.side_effect = fake
        monkeypatch.setattr(run_module, function, spec)


def paths(*runs):
    return {run: {"table": Path(run, "table.parquet")} for run in runs}


def records(path):
    """The records of the log file at ``path``."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def folder_arguments(cleaned, base_dir):
    return {
        run: ({"cleaned_base_dir": cleaned} if run in READS_CLEANED else {})
        | {"base_dir": base_dir}
        for run in RUNS
    }


@pytest.mark.usefixtures("runners")
@pytest.mark.parametrize("folders", [(None, None), (Path("cleaned"), Path("models"))])
def test_every_run_happens_in_order_with_only_the_folders(folders, calls):
    cleaned, base_dir = folders

    result = run_all(cleaned_base_dir=cleaned, base_dir=base_dir)

    assert [run for run, _ in calls] == RUNS
    # No settings are passed, so each run keeps its own defaults.
    assert dict(calls) == folder_arguments(cleaned, base_dir)
    assert result == paths(*RUNS)


@pytest.mark.usefixtures("runners")
@pytest.mark.parametrize(
    ("failed", "skipped"),
    [
        ("route_exits", {}),
        ("business_model", {}),
        (
            "ulcc_exits",
            {
                "ulcc_matching": "ulcc_exits",
                "ulcc_followup": "ulcc_matching",
                "ulcc_thesis_adaptation": "ulcc_followup",
            },
        ),
        (
            "ulcc_matching",
            {"ulcc_followup": "ulcc_matching", "ulcc_thesis_adaptation": "ulcc_followup"},
        ),
        ("ulcc_followup", {"ulcc_thesis_adaptation": "ulcc_followup"}),
        ("ulcc_thesis_adaptation", {}),
    ],
)
def test_a_failure_skips_only_the_runs_that_need_it(failed, skipped, calls, errors):
    errors[failed] = ValueError("bad\n  input")
    path = log.configure()

    with pytest.raises(ModelError) as raised:
        run_all()

    ran = [run for run in RUNS if run not in skipped]
    assert [run for run, _ in calls] == ran
    assert raised.value.failures == errors
    assert raised.value.skipped == skipped
    assert raised.value.written == paths(*(run for run in ran if run != failed))
    assert f"{failed} (ValueError: bad input)" in str(raised.value)
    logged = records(path)
    assert {entry["service"] for entry in logged} == {"modelling"}
    assert [(entry["service_type"], entry["level"], entry["msg"]) for entry in logged] == [
        (run, "INFO", f"skipped: needs {skipped[run]}")
        if run in skipped
        else (run, "DEBUG", "failed")
        if run == failed
        else (run, "INFO", "1 files written")
        for run in RUNS
    ]
    assert [entry["files"] for entry in logged if "files" in entry] == [1] * (len(ran) - 1)
    [failure] = [entry for entry in logged if entry["level"] == "DEBUG"]
    assert failure["error_type"] == "ValueError"
    assert "bad\n  input" in failure["traceback"]


@pytest.mark.usefixtures("runners")
@pytest.mark.parametrize("run", RUNS)
def test_a_named_model_runs_alone(run, calls):
    run_all(run)

    assert [name for name, _ in calls] == [run]


def test_the_thesis_model_runs_only_when_named(monkeypatch, runners, calls):
    spec = create_autospec(run_module.run_thesis_construction_model)
    spec.return_value = {"table": Path("thesis_construction", "table.parquet")}
    monkeypatch.setattr(run_module, "run_thesis_construction_model", spec)

    run_all()
    spec.assert_not_called()

    main(["model", "--only", "thesis_construction"])
    spec.assert_called_once_with(cleaned_base_dir=None, base_dir=None)


@pytest.mark.usefixtures("runners")
@pytest.mark.parametrize("name", ["ulcc", ""])
def test_an_unknown_name_is_refused_before_anything_runs(name, calls, capsys):
    with pytest.raises(ValueError, match="ulcc_thesis_adaptation"):
        run_all(name)
    with pytest.raises(SystemExit) as raised:
        main(["model", "--only", name])

    assert raised.value.code == 2
    assert "ulcc_thesis_adaptation" in capsys.readouterr().err
    assert calls == []


@pytest.mark.usefixtures("runners")
def test_the_command_exits_with_one_line_naming_failures_and_skips(errors):
    errors["route_exits"] = FileNotFoundError("no monthly routes")
    errors["ulcc_followup"] = ValueError("bad match")

    with pytest.raises(SystemExit) as raised:
        main(["model"])

    # A string code is printed alone and exits with status 1.
    assert raised.value.code == (
        "ModelError: Models failed for route_exits (FileNotFoundError: no monthly routes); "
        "ulcc_followup (ValueError: bad match); skipped ulcc_thesis_adaptation"
    )
    assert raised.value.__suppress_context__


def test_real_runs_chain_on_disk_and_report_the_rejected_thesis_sample(tmp_path):
    write_exits(tmp_path)

    with pytest.raises(ModelError) as raised:
        run_all(cleaned_base_dir=tmp_path / "cleaned", base_dir=tmp_path / "all")

    # Only the ulcc cleaned tables exist, and the small sample is not the thesis one.
    failures = raised.value.failures
    assert list(failures) == ["route_exits", "business_model", "ulcc_thesis_adaptation"]
    assert isinstance(failures["ulcc_thesis_adaptation"], ValueError)
    assert "87 exits" in str(failures["ulcc_thesis_adaptation"])
    assert list(raised.value.written) == ["ulcc_exits", "ulcc_matching", "ulcc_followup"]
    assert raised.value.skipped == {}
