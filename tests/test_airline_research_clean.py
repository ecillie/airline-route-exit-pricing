"""``clean`` saves a flight or fare source only when ``--only`` names it."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from airline_research.cleaning import run_all as cleaning
from airline_research.cleaning import save_sources
from airline_research.cleaning.source_tables import SOURCES
from airline_research.cli import main
from airline_research.ingestion import run_all as ingestion
from airline_research.models import run_all as models
from airline_research.robustness import run_all as robustness
from airline_research.util.paths import raw_dir
from airline_research.visualizations import run_all as visualizations


@pytest.fixture
def saves(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, bool]]:
    calls: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        save_sources, "save_source", lambda source, *, force: calls.append((source, force))
    )
    return calls


@pytest.fixture
def cleaned(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str | None, Path | None]]:
    """The topic runs of ``clean``, with the work of every other stage replaced."""
    calls: list[tuple[str | None, Path | None]] = []
    monkeypatch.setattr(
        cleaning,
        "run_all",
        lambda only=None, *, raw_folder=None: calls.append((only, raw_folder)),
    )
    for module in (ingestion, models, robustness, visualizations):
        monkeypatch.setattr(module, "run_all", lambda *args, **kwargs: None)
    # ``thesis`` signs in to the workspace before it downloads.
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", MagicMock())
    return calls


@pytest.mark.parametrize("force", [False, True], ids=["changed-only", "force"])
@pytest.mark.parametrize("source", SOURCES)
def test_a_named_source_is_saved(source: str, force: bool, saves: list, cleaned: list) -> None:
    main(["clean", "--only", source, *(["--force"] if force else [])])

    assert saves == [(source, force)]
    assert cleaned == []


@pytest.mark.parametrize(
    ("argv", "run"),
    [
        (["clean"], (None, None)),
        (["clean", "--local-only"], (None, raw_dir())),
        (["clean", "--only", "ulcc"], ("ulcc", None)),
        (["all"], (None, None)),
        (["all", "--local-only"], (None, raw_dir())),
        (["thesis"], ("thesis_construction", None)),
        (["thesis", "--local-only"], ("thesis_construction", raw_dir())),
    ],
    ids=["clean", "clean-local", "topic", "all", "all-local", "thesis", "thesis-local"],
)
def test_without_a_named_source_only_topics_are_cleaned(
    argv: list[str], run: tuple, saves: list, cleaned: list
) -> None:
    main(argv)

    assert cleaned == [run]
    assert saves == []


@pytest.mark.parametrize(
    ("stage", "expected"),
    [
        ("ingest", "run only this topic --"),
        ("clean", "run only this topic or source --"),
        ("model", "run only this topic --"),
        ("robustness", "run only this topic --"),
        ("visualize", "run only this topic --"),
    ],
)
def test_only_the_help_of_clean_offers_a_source(
    stage: str, expected: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main([stage, "--help"])

    assert exit_info.value.code == 0
    # argparse wraps the help to the terminal width. The dashes start the next option.
    assert expected in " ".join(capsys.readouterr().out.split())


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        *[
            (["clean", "--only", source, "--local-only"], "saved only in Databricks")
            for source in SOURCES
        ],
        (["clean", "--force"], "--force needs --only with a source name"),
        (["clean", "--only", "ulcc", "--force"], "--force needs --only with a source name"),
        (["clean", "--local-only", "--force"], "--force needs --only with a source name"),
    ],
)
def test_refused_options_run_nothing(
    argv: list[str],
    message: str,
    saves: list,
    cleaned: list,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(argv)

    assert exit_info.value.code == 2
    assert message in capsys.readouterr().err
    assert saves == []
    assert cleaned == []
