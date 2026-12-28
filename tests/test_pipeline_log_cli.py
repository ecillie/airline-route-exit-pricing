import json
import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from airline_research.cleaning import run_all as cleaning
from airline_research.cli import main
from airline_research.ingestion import run_all as ingestion
from airline_research.models import run_all as models
from airline_research.robustness import run_all as robustness
from airline_research.util import log
from airline_research.visualizations import run_all as visualizations

SERVICES = {
    "ingest": (ingestion, "ingestion"),
    "clean": (cleaning, "cleaning"),
    "model": (models, "modelling"),
    "robustness": (robustness, "robustness"),
    "visualize": (visualizations, "visualization"),
}


def entries() -> list[dict]:
    [path] = Path(os.environ[log.LOG_DIR_VARIABLE]).glob("*.log")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def outcomes() -> list[tuple[str, str | None, str | None]]:
    return [(entry["msg"], entry["service"], entry["service_type"]) for entry in entries()]


@pytest.fixture(autouse=True)
def stages(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every stage prints one line in place of its work."""
    # ``ingest`` checks the login before its work.
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", MagicMock)
    for module, service in SERVICES.values():
        monkeypatch.setattr(
            module, "run_all", lambda only=None, *, service=service, **_: print(service, only)
        )


def fail_cleaning_with(monkeypatch: pytest.MonkeyPatch, error: BaseException) -> None:
    def run_all(only: str | None = None) -> None:
        raise error

    monkeypatch.setattr(cleaning, "run_all", run_all)


@pytest.mark.parametrize("stage", SERVICES)
def test_a_command_files_its_start_and_finish_and_prints_only_its_own_output(
    stage: str, capsys: pytest.CaptureFixture[str]
) -> None:
    service = SERVICES[stage][1]

    main([stage])

    assert capsys.readouterr().out == f"{service} None\n"
    assert outcomes() == [("started", service, None), ("finished", service, None)]
    assert entries()[-1]["duration_seconds"] >= 0


def test_the_named_topic_is_the_service_type() -> None:
    main(["clean", "--only", "route_exits"])

    assert {entry["service_type"] for entry in entries()} == {"route_exits"}


@pytest.mark.parametrize(
    ("command", "stage_names"),
    [
        ("all", ["clean", "model", "robustness", "visualize"]),
        ("thesis", ["ingest", "clean", "model", "robustness", "visualize"]),
    ],
)
def test_a_multi_stage_command_files_each_stage_once(command: str, stage_names: list[str]) -> None:
    main([command])

    service_type = "thesis_construction" if command == "thesis" else None
    assert outcomes() == [
        (message, SERVICES[stage][1], service_type)
        for stage in stage_names
        for message in ("started", "finished")
    ]


@pytest.mark.parametrize("debug", [False, True])
def test_a_failure_is_filed_with_its_traceback_and_left_to_the_caller_to_show(
    debug: bool, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fail_cleaning_with(monkeypatch, ValueError("no fare"))

    with pytest.raises(ValueError if debug else SystemExit) as raised:
        main(["all", "--debug"] if debug else ["all"])

    assert str(raised.value) == ("no fare" if debug else "ValueError: no fare")
    assert "no fare" not in capsys.readouterr().err
    start, failure = entries()
    assert start["msg"] == "started"
    assert failure["level"] == "ERROR"
    assert (failure["service"], failure["error_type"]) == ("cleaning", "ValueError")
    assert "no fare" in failure["traceback"]
    assert failure["duration_seconds"] >= 0
    assert "file_only" not in failure


def test_an_interrupt_is_filed_and_still_raised(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fail_cleaning_with(monkeypatch, KeyboardInterrupt())

    with pytest.raises(KeyboardInterrupt):
        main(["clean"])

    assert "ERROR" not in capsys.readouterr().err
    assert (entries()[-1]["level"], entries()[-1]["error_type"]) == ("ERROR", "KeyboardInterrupt")


def test_options_a_topic_refuses_are_filed_as_a_failure(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["ingest", "--force"])

    assert capsys.readouterr().err.count("--force needs --only") == 1
    start, rejection, failure = entries()
    assert [start["msg"], failure["msg"]] == ["started", "failed"]
    assert rejection["msg"].startswith("--force needs --only")
    assert (rejection["level"], rejection["service"]) == ("ERROR", "ingestion")
    assert rejection["arguments"] == ["ingest", "--force"]


@pytest.mark.parametrize(
    ("argv", "problem", "service"),
    [
        ([], "the following arguments are required: stage", None),
        (["clena"], "invalid choice: 'clena'", None),
        (["clean", "--only", "nope"], "invalid choice: 'nope'", "cleaning"),
        (["clean", "--nonsense"], "unrecognized arguments: --nonsense", "cleaning"),
        (["all", "--nonsense"], "unrecognized arguments: --nonsense", None),
        (["model", "--ulcc", "NK"], "--ulcc needs --only", "modelling"),
    ],
)
def test_rejected_arguments_are_filed_once_and_shown_once(
    argv: list[str], problem: str, service: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as raised:
        main(argv)

    assert raised.value.code == 2
    [entry] = entries()
    assert problem in entry["msg"]
    assert (entry["level"], entry["service"]) == ("ERROR", service)
    assert entry["arguments"] == argv
    assert "file_only" not in entry
    shown = capsys.readouterr().err
    assert shown.startswith("usage: airline-research")
    assert shown.count("usage:") == shown.count(entry["msg"]) == 1
    assert "ERROR" not in shown


def test_help_leaves_no_log_file() -> None:
    with pytest.raises(SystemExit) as raised:
        main(["clean", "--help"])

    assert raised.value.code == 0
    assert not list(Path(os.environ[log.LOG_DIR_VARIABLE]).glob("*.log"))
