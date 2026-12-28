import json
import logging
import os
import re
import warnings
from datetime import datetime
from pathlib import Path

import pytest

from airline_research.util import log, paths

logger = logging.getLogger("airline_research.tests.pipeline_log")


def entries(path: Path | None) -> list[dict]:
    assert path is not None
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_a_message_reaches_the_terminal_as_text_and_the_file_as_json(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = log.configure()

    with log.log_context("ingestion", "db1b"):
        logger.info("downloaded %d files", 3, extra={"target": Path("data/raw")})

    out, err = capsys.readouterr()
    assert out == ""
    assert re.fullmatch(r"\d\d:\d\d:\d\d INFO ingestion/db1b  downloaded 3 files\n", err)
    directory = Path(os.environ[log.LOG_DIR_VARIABLE])
    assert path == directory / f"airline-research-{datetime.now():%Y-%m-%d}.log"
    [entry] = entries(path)
    assert datetime.fromisoformat(entry.pop("time")).utcoffset() is not None
    assert entry.pop("run_id")
    assert entry.pop("line") > 0
    assert entry == {
        "level": "INFO",
        "service": "ingestion",
        "service_type": "db1b",
        "msg": "downloaded 3 files",
        "logger": logger.name,
        "target": str(Path("data/raw")),
    }


def test_the_terminal_shows_messages_without_configuration(
    capsys: pytest.CaptureFixture[str],
) -> None:
    logger.info("ready")

    assert re.fullmatch(r"\d\d:\d\d:\d\d INFO  ready\n", capsys.readouterr().err)


def test_a_library_logging_on_the_root_logger_repeats_no_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Restored inside the test, before pytest removes its own handlers from the root logger.
    with monkeypatch.context() as patch:
        patch.setattr(logging.root, "handlers", [])
        log.configure()

        logging.debug("library signed in")
        logger.info("once")
        logger.warning("careful")
        logging.getLogger("library").warning("slow reply")

    err = capsys.readouterr().err
    assert [err.count(text) for text in ("once", "careful", "slow reply")] == [1, 1, 1]


@pytest.mark.parametrize("debug", [False, True])
def test_debug_is_always_filed_and_shown_only_on_request(
    debug: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    path = log.configure(debug=debug)

    logger.debug("row detail")

    assert ("row detail" in capsys.readouterr().err) is debug
    assert [entry["msg"] for entry in entries(path)] == ["row detail"]


def test_configuring_again_repeats_no_line_and_keeps_debug(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = log.configure(debug=True)

    assert log.configure() == path
    logger.debug("once")
    warnings.warn("careful", stacklevel=1)

    err = capsys.readouterr().err
    assert err.count("DEBUG  once") == 1
    assert err.count("UserWarning: careful") == 1
    assert [entry["level"] for entry in entries(path)] == ["DEBUG", "WARNING"]


def test_an_error_keeps_its_traceback_in_the_file_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = log.configure()

    try:
        raise KeyError("fare")
    except KeyError:
        logger.exception("cleaning failed")

    err = capsys.readouterr().err
    assert "ERROR  cleaning failed" in err
    assert "Traceback" not in err
    [entry] = entries(path)
    assert entry["error_type"] == "KeyError"
    assert "raise KeyError" in entry["traceback"]


def test_nested_contexts_inherit_and_then_restore_the_outer_values() -> None:
    path = log.configure()

    with log.log_context("models"):
        with log.log_context(service_type="thesis"):
            logger.info("inner")
        logger.info("outer")
    logger.info("outside")

    assert [(entry["service"], entry["service_type"]) for entry in entries(path)] == [
        ("models", "thesis"),
        ("models", None),
        (None, None),
    ]


def test_values_without_a_json_form_still_give_a_valid_line() -> None:
    path = log.configure()

    logger.info("shares", extra={"mean": float("nan"), "by_route": {("A", "B"): 1}})

    [entry] = entries(path)
    assert entry["mean"] == "nan"
    assert entry["by_route"] == "{('A', 'B'): 1}"


def test_the_log_directory_defaults_to_the_project_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(log.LOG_DIR_VARIABLE)
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)

    path = log.configure()

    assert path is not None
    assert path.parent == tmp_path / ".logs"


def test_an_unusable_log_directory_warns_once_and_carries_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("")
    monkeypatch.setenv(log.LOG_DIR_VARIABLE, str(blocker))

    assert log.configure() is None
    assert log.configure() is None
    logger.info("still running")

    err = capsys.readouterr().err
    assert err.count("No log file") == 1
    assert "still running" in err
