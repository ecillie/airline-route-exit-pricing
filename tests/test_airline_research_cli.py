import importlib
import re
import sys
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

import pytest

from airline_research.cleaning import run_all as cleaning
from airline_research.cli import main, topics
from airline_research.ingestion import run_all as ingestion
from airline_research.models import run_all as models
from airline_research.robustness import run_all as robustness
from airline_research.visualizations import run_all as visualizations

STAGES = {
    "clean": (cleaning, "route_exits"),
    "model": (models, "ulcc_exits"),
    "robustness": (robustness, "parallel-trends"),
    "visualize": (visualizations, "scoring"),
}


@pytest.fixture(autouse=True)
def topic_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """An empty folder standing in for ``cli/topics``, so each test chooses its modules."""
    monkeypatch.setattr(topics, "__path__", [str(tmp_path)])
    prefix = f"{topics.__name__}."
    for name in [name for name in sys.modules if name.startswith(prefix)]:
        monkeypatch.delitem(sys.modules, name)
        monkeypatch.delattr(topics, name.rsplit(".", 1)[1], raising=False)
    before = set(sys.modules)
    yield tmp_path
    for name in set(sys.modules) - before:
        if name.startswith(prefix):
            del sys.modules[name]
            vars(topics).pop(name.rsplit(".", 1)[1], None)


def add_topic(folder: Path, name: str, flag: str) -> None:
    (folder / f"{name}.py").write_text(
        dedent(f"""\
            def add_arguments(parser):
                parser.add_argument("{flag}", type=int, default=1)

            def run(args):
                print("{name}", args.only, vars(args)["{flag[2:].replace("-", "_")}"])
        """)
    )
    importlib.invalidate_caches()


@pytest.fixture(scope="module")
def preimported_topic(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """A stand-in ``model_ulcc_exits`` imported before ``topic_folder`` runs, being wider scoped."""
    folder = tmp_path_factory.mktemp("preimported")
    add_topic(folder, "model_ulcc_exits", "--stale")
    short_name = "model_ulcc_exits"
    name = f"{topics.__name__}.{short_name}"
    with pytest.MonkeyPatch.context() as patch:
        # Recording both first makes leaving the context restore them.
        patch.setitem(sys.modules, name, None)
        patch.setattr(topics, short_name, None, raising=False)
        del sys.modules[name]
        patch.setattr(topics, "__path__", [str(folder)])
        importlib.import_module(name)
        yield


@pytest.fixture
def stage_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str | None]]:
    calls: list[tuple[str, str | None]] = []
    for stage, (module, _) in STAGES.items():
        monkeypatch.setattr(
            module, "run_all", lambda only=None, stage=stage: calls.append((stage, only))
        )
    return calls


@pytest.mark.parametrize("stage", STAGES)
def test_stage_runs_every_topic_or_the_one_named(
    stage: str, stage_calls: list[tuple[str, str | None]]
) -> None:
    topic = STAGES[stage][1]

    main([stage])
    main([stage, "--only", topic])

    assert stage_calls == [(stage, None), (stage, topic)]


@pytest.mark.parametrize(
    "argv",
    [
        ["model", "--only", "ulcc_exits", "--controls", "3"],
        ["model", "--controls=3", "--only=ulcc_exits"],
    ],
)
def test_topic_module_runs_with_its_options(
    argv: list[str],
    topic_folder: Path,
    stage_calls: list[tuple[str, str | None]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    add_topic(topic_folder, "model_ulcc_exits", "--controls")

    main(argv)

    assert capsys.readouterr().out == "model_ulcc_exits ulcc_exits 3\n"
    assert stage_calls == []


@pytest.mark.usefixtures("preimported_topic")
def test_fake_topic_replaces_an_already_imported_module(
    topic_folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add_topic(topic_folder, "model_ulcc_exits", "--controls")

    main(["model", "--only", "ulcc_exits", "--controls", "3"])

    assert capsys.readouterr().out == "model_ulcc_exits ulcc_exits 3\n"


def test_hyphenated_topic_finds_its_underscored_module(
    topic_folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add_topic(topic_folder, "robustness_parallel_trends", "--window")

    main(["robustness", "--only", "parallel-trends", "--window", "-4"])

    assert capsys.readouterr().out == "robustness_parallel_trends parallel-trends -4\n"


def test_two_topics_may_use_the_same_flag(
    topic_folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add_topic(topic_folder, "model_ulcc_exits", "--controls")
    add_topic(topic_folder, "model_ulcc_matching", "--controls")

    main(["model", "--only", "ulcc_matching", "--controls", "5"])

    assert capsys.readouterr().out == "model_ulcc_matching ulcc_matching 5\n"


def test_stage_module_takes_shared_options_without_only(
    topic_folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add_topic(topic_folder, "clean", "--year")

    main(["clean", "--year", "2020"])
    main(["clean", "--only", "ulcc", "--year", "2021"])

    assert capsys.readouterr().out == "clean None 2020\nclean ulcc 2021\n"


@pytest.mark.parametrize(
    ("argv", "needed"),
    [
        (["model", "--controls", "2"], "--only ulcc_exits"),
        (["model", "--only", "route_exits", "--controls=2"], "--only ulcc_exits"),
        (["model", "--shared", "2"], "--only ulcc_matching or --only ulcc_followup"),
    ],
)
def test_topic_option_without_its_only_names_it(
    argv: list[str],
    needed: str,
    topic_folder: Path,
    stage_calls: list[tuple[str, str | None]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    add_topic(topic_folder, "model_ulcc_exits", "--controls")
    add_topic(topic_folder, "model_ulcc_matching", "--shared")
    add_topic(topic_folder, "model_ulcc_followup", "--shared")

    with pytest.raises(SystemExit) as exit_info:
        main(argv)

    assert exit_info.value.code != 0
    assert f"needs {needed}\n" in capsys.readouterr().err
    assert stage_calls == []


@pytest.mark.parametrize("argv", [["model", "--nonsense"], ["model", "--onl", "ulcc_exits"]])
def test_unknown_option_is_rejected(
    argv: list[str],
    stage_calls: list[tuple[str, str | None]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(argv)

    assert exit_info.value.code != 0
    assert "unrecognized arguments" in capsys.readouterr().err
    assert stage_calls == []


def test_help_lists_the_selected_topic_options(
    topic_folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add_topic(topic_folder, "model_ulcc_exits", "--controls")

    with pytest.raises(SystemExit) as exit_info:
        main(["model", "--only", "ulcc_exits", "--help"])

    assert exit_info.value.code == 0
    assert "--controls" in capsys.readouterr().out


@pytest.mark.parametrize("stage", ["clean", "all"])
def test_local_only_help_covers_every_raw_source(
    stage: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main([stage, "--help"])

    assert exit_info.value.code == 0
    # argparse wraps the help to the terminal width.
    help_text = " ".join(capsys.readouterr().out.split())
    expected = "read every raw source from the raw-data folder, without the Databricks volume"
    assert expected in help_text


def fail(*args: object, **kwargs: object) -> None:
    raise ValueError("table is\nmissing")


@pytest.fixture
def no_volume(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand in for the raw sources, so that ``clean`` does not connect to Databricks."""
    sources = SimpleNamespace(topic=lambda name: nullcontext(Path(name)))
    monkeypatch.setattr(cleaning, "open_raw_sources", lambda topics: nullcontext(sources))


@pytest.fixture
def failing_clean_topic(no_volume: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(cleaning._TOPICS, "ulcc", fail)


@pytest.mark.usefixtures("failing_clean_topic")
def test_failing_topic_exits_with_one_line() -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["clean", "--only", "ulcc"])

    message = exit_info.value.code
    assert isinstance(message, str)
    assert "ValueError: table is missing" in message
    assert "\n" not in message
    assert exit_info.value.__suppress_context__


@pytest.mark.usefixtures("no_volume")
@pytest.mark.parametrize(
    ("stage", "table", "topic"),
    [
        ("ingest", ingestion._SOURCES, "p12"),
        ("clean", cleaning._TOPICS, "ulcc"),
        ("model", models._RUNS, "ulcc_exits"),
        ("visualize", visualizations._REPORTS, "scoring"),
    ],
)
def test_failing_topic_is_named_on_one_line_across_both_streams(
    stage: str,
    table: dict[str, object],
    topic: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setitem(table, topic, fail)
    monkeypatch.setattr(ingestion, "raw_dir", lambda: tmp_path)

    with pytest.raises(SystemExit) as exit_info:
        main([stage, "--only", topic])

    captured = capsys.readouterr()
    # The interpreter writes a string exit code to stderr.
    lines = f"{captured.out}{captured.err}{exit_info.value.code}\n".splitlines()
    # INFO log lines report progress, so they do not state the failure.
    statements = [line for line in lines if not re.match(r"\d\d:\d\d:\d\d INFO ", line)]
    assert sum(topic in line for line in statements) == 1


@pytest.mark.usefixtures("failing_clean_topic")
@pytest.mark.parametrize(
    "argv",
    [
        ["--debug", "clean", "--only", "ulcc"],
        ["clean", "--only", "ulcc", "--debug"],
    ],
)
def test_debug_lets_the_failure_propagate(argv: list[str]) -> None:
    with pytest.raises(cleaning.CleaningError):
        main(argv)
