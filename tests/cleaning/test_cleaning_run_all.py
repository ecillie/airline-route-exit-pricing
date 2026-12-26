"""run_all and `airline-research clean` run the cleaners and report failures together."""

import json
from pathlib import Path
from unittest.mock import create_autospec

import pytest

from airline_research.cleaning import run_all as run_module
from airline_research.cleaning.run_all import CleaningError, run_all
from airline_research.cli import main
from airline_research.util import log

PLAIN = ["route_exits", "ulcc", "business_model", "flights"]
TOPICS = [*PLAIN, "thesis_construction"]


@pytest.fixture
def calls():
    """The topics run so far, in order, with the arguments each was given."""
    return []


@pytest.fixture
def errors():
    """Topics named here raise their exception instead of returning paths."""
    return {}


@pytest.fixture(autouse=True)
def runners(monkeypatch, tmp_path, calls, errors):
    """Replace each topic's run function with one that keeps its signature and touches no data."""
    monkeypatch.setattr(run_module, "raw_dir", lambda: tmp_path / "usual_raw")
    for topic in TOPICS:

        def fake(topic=topic, **kwargs):
            calls.append((topic, kwargs))
            if topic in errors:
                raise errors[topic]
            return {"table": Path(topic, "table.parquet")}

        name = f"run_{topic}"
        spec = create_autospec(getattr(run_module, name))
        spec.side_effect = fake
        monkeypatch.setattr(run_module, name, spec)


def paths(*topics):
    return {topic: {"table": Path(topic, "table.parquet")} for topic in topics}


def records(path):
    """The records of the log file at ``path``."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def folder_arguments(raw, base_dir):
    return {
        "route_exits": {
            "t100_folders": (raw / "t100",),
            "marketing_folder": raw / "on_time",
            "base_dir": base_dir,
        },
        "ulcc": {
            "t100_folders": (raw / "t100",),
            "db1b_folders": (raw / "db1b",),
            "base_dir": base_dir,
        },
        "business_model": {"raw_folder": raw, "base_dir": base_dir},
        "flights": {"raw_folder": raw, "base_dir": base_dir},
        "thesis_construction": {"raw_folder": raw, "base_dir": base_dir},
    }


def test_no_topic_runs_all_but_the_named_only_one_in_order(calls):
    result = run_all()

    assert [topic for topic, _ in calls] == PLAIN
    assert result == paths(*PLAIN)


@pytest.mark.parametrize("topic", TOPICS)
def test_a_named_topic_runs_alone(topic, calls):
    result = run_all(topic)

    assert [name for name, _ in calls] == [topic]
    assert result == paths(topic)


@pytest.mark.parametrize("name", ["route-exits", ""])
def test_an_unknown_topic_lists_the_topics_and_runs_nothing(name, calls):
    with pytest.raises(ValueError) as raised:
        run_all(name)

    assert all(topic in str(raised.value) for topic in TOPICS)
    assert calls == []


def test_failed_topics_do_not_stop_the_others_and_are_reported_together(calls, errors):
    errors["route_exits"] = FileNotFoundError("no t100 manifest")
    errors["business_model"] = ValueError("bad carrier year")

    with pytest.raises(CleaningError) as raised:
        run_all()

    assert [topic for topic, _ in calls] == PLAIN
    assert raised.value.failures == errors
    assert raised.value.written == paths("ulcc", "flights")
    message = str(raised.value)
    assert "route_exits (FileNotFoundError: no t100 manifest)" in message
    assert "business_model (ValueError: bad carrier year)" in message


def test_a_failed_named_topic_raises_the_same_error(errors):
    errors["flights"] = KeyError("carrier")

    with pytest.raises(CleaningError) as raised:
        run_all("flights")

    assert raised.value.failures == errors
    assert raised.value.written == {}


@pytest.mark.parametrize("topic", TOPICS)
def test_given_folders_reach_the_topic(topic, tmp_path, calls):
    raw, cleaned = tmp_path / "raw", tmp_path / "cleaned"

    run_all(topic, raw_folder=raw, base_dir=cleaned)

    assert calls == [(topic, folder_arguments(raw, cleaned)[topic])]


@pytest.mark.parametrize("topic", TOPICS)
def test_without_folders_the_topic_uses_the_usual_ones(topic, tmp_path, calls):
    run_all(topic)

    # A base_dir of None is each topic's own default, the cleaned folder.
    assert calls == [(topic, folder_arguments(tmp_path / "usual_raw", None)[topic])]


@pytest.mark.parametrize("name", ["route-exits", ""])
def test_the_command_refuses_an_unknown_topic_before_running(name, calls, capsys):
    with pytest.raises(SystemExit) as raised:
        main(["clean", "--only", name])

    assert raised.value.code == 2
    message = capsys.readouterr().err
    assert all(topic in message for topic in TOPICS)
    assert calls == []


def test_the_command_exits_with_each_failed_topic_and_its_cause(calls, errors):
    errors["route_exits"] = FileNotFoundError("no t100 manifest")
    errors["business_model"] = ValueError("bad carrier year")

    with pytest.raises(SystemExit) as raised:
        main(["clean"])

    assert [topic for topic, _ in calls] == PLAIN
    # A string code is printed alone and exits with status 1.
    assert raised.value.code == (
        "CleaningError: Cleaning failed for route_exits (FileNotFoundError: no t100 manifest); "
        "business_model (ValueError: bad carrier year)"
    )
    assert raised.value.__suppress_context__


def test_the_log_counts_each_topics_tables_and_traces_a_failed_one(errors):
    errors["ulcc"] = ValueError("bad carrier year")
    path = log.configure()

    with pytest.raises(CleaningError):
        run_all()

    logged = records(path)
    assert {entry["service"] for entry in logged} == {"cleaning"}
    assert [
        (entry["service_type"], entry["level"], entry["msg"], entry.get("tables"))
        for entry in logged
    ] == [
        ("route_exits", "INFO", "1 tables written", 1),
        ("ulcc", "DEBUG", "failed", None),
        ("business_model", "INFO", "1 tables written", 1),
        ("flights", "INFO", "1 tables written", 1),
    ]
    assert logged[1]["error_type"] == "ValueError"
    assert "bad carrier year" in logged[1]["traceback"]
