"""run_all and its command run the topic cleaners and report their failures together."""

from pathlib import Path
from unittest.mock import create_autospec

import pytest

from airline_research.cleaning import run_all as run_module
from airline_research.cleaning.run_all import CleaningError, main, run_all

TOPICS = ["route_exits", "ulcc", "business_model", "flights"]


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
    }


def test_no_topic_runs_all_four_in_order_and_returns_their_paths(calls):
    result = run_all()

    assert [topic for topic, _ in calls] == TOPICS
    assert result == paths(*TOPICS)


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

    assert [topic for topic, _ in calls] == TOPICS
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


def test_given_folders_reach_every_topic(tmp_path, calls):
    raw, cleaned = tmp_path / "raw", tmp_path / "cleaned"

    run_all(raw_folder=raw, base_dir=cleaned)

    assert dict(calls) == folder_arguments(raw, cleaned)


def test_without_folders_every_topic_uses_the_usual_ones(tmp_path, calls):
    run_all()

    # A base_dir of None is each topic's own default, the cleaned folder.
    assert dict(calls) == folder_arguments(tmp_path / "usual_raw", None)


def test_the_command_without_an_option_cleans_every_topic(calls):
    main([])

    assert [topic for topic, _ in calls] == TOPICS


@pytest.mark.parametrize("topic", TOPICS)
def test_the_command_cleans_only_the_named_topic(topic, calls):
    main(["--only", topic])

    assert [name for name, _ in calls] == [topic]


@pytest.mark.parametrize("name", ["route-exits", ""])
def test_the_command_refuses_an_unknown_topic_before_running(name, calls, capsys):
    with pytest.raises(SystemExit) as raised:
        main(["--only", name])

    assert raised.value.code == 2
    message = capsys.readouterr().err
    assert all(topic in message for topic in TOPICS)
    assert calls == []


def test_the_command_exits_with_each_failed_topic_and_its_cause(calls, errors):
    errors["route_exits"] = FileNotFoundError("no t100 manifest")
    errors["business_model"] = ValueError("bad carrier year")

    with pytest.raises(SystemExit) as raised:
        main([])

    assert [topic for topic, _ in calls] == TOPICS
    # A string code is printed alone and exits with status 1.
    assert raised.value.code == (
        "Cleaning failed for route_exits (FileNotFoundError: no t100 manifest); "
        "business_model (ValueError: bad carrier year)"
    )
    assert raised.value.__suppress_context__
