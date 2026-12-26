import pytest

from airline_research import cli
from airline_research.cleaning import run_all as cleaning
from airline_research.cli import main
from airline_research.ingestion import run_all as ingestion
from airline_research.models import run_all as models
from airline_research.robustness import run_all as robustness
from airline_research.visualizations import run_all as visualizations

STAGES = {
    "clean": cleaning,
    "model": models,
    "robustness": robustness,
    "visualize": visualizations,
}


class Pipeline:
    """Records the stages run, failing the one named by ``broken``."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None]] = []
        self.broken: str | None = None

    def run(self, stage: str, only: str | None) -> None:
        self.calls.append((stage, only))
        if stage == self.broken:
            raise ValueError(f"{stage} table is\nmissing")


@pytest.fixture
def pipeline(monkeypatch: pytest.MonkeyPatch) -> Pipeline:
    pipeline = Pipeline()
    # No topic modules, so each stage goes to its stubbed run_all.
    monkeypatch.setattr(cli, "_find_module", lambda name: None)
    for stage, module in {**STAGES, "ingest": ingestion}.items():
        monkeypatch.setattr(
            module, "run_all", lambda only=None, stage=stage: pipeline.run(stage, only)
        )
    return pipeline


def test_all_runs_each_stage_in_order_without_ingesting(pipeline: Pipeline) -> None:
    main(["all"])

    assert pipeline.calls == [(stage, None) for stage in STAGES]


@pytest.mark.parametrize("broken", STAGES)
def test_all_stops_at_the_stage_that_fails(broken: str, pipeline: Pipeline) -> None:
    pipeline.broken = broken

    with pytest.raises(SystemExit) as exit_info:
        main(["all"])

    assert exit_info.value.code == f"ValueError: {broken} table is missing"
    ran = [stage for stage, _ in pipeline.calls]
    assert ran == list(STAGES)[: list(STAGES).index(broken) + 1]


@pytest.mark.parametrize("argv", [["--debug", "all"], ["all", "--debug"]])
def test_all_with_debug_propagates_the_failure(argv: list[str], pipeline: Pipeline) -> None:
    pipeline.broken = "model"

    with pytest.raises(ValueError, match="model table"):
        main(argv)

    assert pipeline.calls == [("clean", None), ("model", None)]


@pytest.mark.parametrize(
    "option",
    [["--only", "ulcc"], ["--only=scoring"], ["--controls-per-treated", "2"]],
    ids=["only", "only-equals", "topic-flag"],
)
def test_all_rejects_topic_options(
    option: list[str], pipeline: Pipeline, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["all", *option])

    assert exit_info.value.code != 0
    assert f"unrecognized arguments: {' '.join(option)}" in capsys.readouterr().err
    assert pipeline.calls == []


THESIS_CALLS = [(stage, "thesis_construction") for stage in ("ingest", *STAGES)]


def test_thesis_downloads_then_runs_each_stage_for_the_thesis_topic(pipeline: Pipeline) -> None:
    main(["thesis"])

    assert pipeline.calls == THESIS_CALLS


def test_thesis_stops_at_the_stage_that_fails(pipeline: Pipeline) -> None:
    pipeline.broken = "clean"

    with pytest.raises(SystemExit) as exit_info:
        main(["thesis"])

    assert exit_info.value.code == "ValueError: clean table is missing"
    assert pipeline.calls == THESIS_CALLS[:2]
