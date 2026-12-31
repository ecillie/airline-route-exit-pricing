"""run_all and `airline-research clean` run the cleaners and report failures together."""

import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import create_autospec

import pytest

from airline_research.cleaning import run_all as run_module
from airline_research.cleaning.raw_sources import IncompleteSourceError, VolumeAccessError
from airline_research.cleaning.run_all import CleaningError, run_all
from airline_research.cli import main
from airline_research.util import log

PLAIN = ["route_exits", "ulcc", "business_model"]
TOPICS = [*PLAIN, "thesis_construction"]


@pytest.fixture
def calls():
    """The topics run so far, in order, with the arguments each was given."""
    return []


@pytest.fixture
def errors():
    """Topics named here raise their exception instead of returning paths."""
    return {}


@pytest.fixture
def events():
    """The opening of the sources, each topic's folder and each topic's run, in order."""
    return []


@pytest.fixture(autouse=True)
def runners(monkeypatch, calls, errors, events):
    """Replace each topic's run function with one that keeps its signature and touches no data."""
    for topic in TOPICS:

        def fake(topic=topic, **kwargs):
            events.append(("run", topic))
            calls.append((topic, kwargs))
            if topic in errors:
                raise errors[topic]
            return {"table": Path(topic, "table.parquet")}

        name = f"run_{topic}"
        spec = create_autospec(getattr(run_module, name))
        spec.side_effect = fake
        monkeypatch.setattr(run_module, name, spec)


class Sources:
    """A stand-in for ``open_raw_sources``: a fetched folder for each topic, without a volume."""

    def __init__(self, fetched, events):
        self.fetched = fetched
        self.events = events
        self.unreadable = None
        self.incomplete = {}

    @contextmanager
    def __call__(self, topics):
        self.events.append(("open", list(topics)))
        if self.unreadable:
            raise self.unreadable
        yield self
        self.events.append(("close",))

    @contextmanager
    def topic(self, name):
        if name in self.incomplete:
            raise self.incomplete[name]
        self.events.append(("enter", name))
        try:
            yield self.fetched / name
        finally:
            self.events.append(("exit", name))


@pytest.fixture(autouse=True)
def sources(monkeypatch, tmp_path, events):
    fake = Sources(tmp_path / "fetched", events)
    monkeypatch.setattr(run_module, "open_raw_sources", fake)
    return fake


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
    assert raised.value.written == paths("ulcc")
    message = str(raised.value)
    assert "route_exits (FileNotFoundError: no t100 manifest)" in message
    assert "business_model (ValueError: bad carrier year)" in message


def test_a_failed_named_topic_raises_the_same_error(errors):
    errors["business_model"] = KeyError("carrier")

    with pytest.raises(CleaningError) as raised:
        run_all("business_model")

    assert raised.value.failures == errors
    assert raised.value.written == {}


@pytest.mark.parametrize("topic", TOPICS)
def test_given_folders_reach_the_topic_without_opening_the_volume(topic, tmp_path, calls, events):
    raw, cleaned = tmp_path / "raw", tmp_path / "cleaned"

    run_all(topic, raw_folder=raw, base_dir=cleaned)

    assert calls == [(topic, folder_arguments(raw, cleaned)[topic])]
    assert events == [("run", topic)]
    # A missing raw folder stays missing.
    assert not raw.exists()


@pytest.mark.parametrize("topic", TOPICS)
def test_without_folders_the_topic_reads_the_folder_fetched_for_it(topic, tmp_path, calls):
    run_all(topic)

    # A base_dir of None is each topic's own default, the cleaned folder.
    expected = folder_arguments(tmp_path / "fetched" / topic, None)
    assert calls == [(topic, expected[topic])]


def test_a_full_run_opens_the_sources_once_and_runs_each_topic_inside_its_own(events):
    run_all()

    inside = [(step, topic) for topic in PLAIN for step in ("enter", "run", "exit")]
    assert events == [("open", PLAIN), *inside, ("close",)]


def test_a_topic_with_an_incomplete_source_fails_and_the_others_run(calls, sources):
    missing = IncompleteSourceError("The volume lacks p12 periods 2024")
    sources.incomplete["business_model"] = missing

    with pytest.raises(CleaningError) as raised:
        run_all()

    assert [topic for topic, _ in calls] == ["route_exits", "ulcc"]
    assert raised.value.failures == {"business_model": missing}
    assert raised.value.written == paths("route_exits", "ulcc")


def test_an_unreadable_volume_ends_the_run_with_its_own_error(calls, sources):
    sources.unreadable = VolumeAccessError("Cannot read the volume")

    with pytest.raises(VolumeAccessError) as raised:
        run_all()

    assert raised.value is sources.unreadable
    assert calls == []


def test_clean_local_only_reads_the_usual_raw_folder(monkeypatch, tmp_path, calls, events):
    monkeypatch.setattr("airline_research.cli.raw_dir", lambda: tmp_path / "local")

    main(["clean", "--local-only"])

    expected = folder_arguments(tmp_path / "local", None)
    assert calls == [(topic, expected[topic]) for topic in PLAIN]
    assert events == [("run", topic) for topic in PLAIN]


def test_clean_reads_the_sources_from_the_volume(events):
    main(["clean"])

    assert events[0] == ("open", PLAIN)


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
    ]
    assert logged[1]["error_type"] == "ValueError"
    assert "bad carrier year" in logged[1]["traceback"]
