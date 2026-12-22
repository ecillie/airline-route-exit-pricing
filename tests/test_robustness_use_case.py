from pathlib import Path

import pandas as pd
import pytest

from airline_research.ulcc.robustness import EventStudySettings
from airline_research.ulcc.robustness_checks.domain import (
    RobustnessCheck,
    RobustnessOptions,
)
from airline_research.ulcc.robustness_checks.use_cases import (
    RobustnessDependencies,
    run_robustness_checks,
)


@pytest.fixture
def spillover_dependencies() -> RobustnessDependencies:
    spillover = pd.DataFrame({"quarter": [pd.Period("2023Q1", freq="Q")]})

    def read_stacked(path: Path) -> pd.DataFrame:
        raise AssertionError(f"Unselected stacked panel read: {path}")

    def estimate_event(
        panel: pd.DataFrame, outcome: str, settings: EventStudySettings
    ) -> tuple[pd.DataFrame, pd.DataFrame, object]:
        assert panel is spillover
        assert outcome == "log_spillover_average_fare"
        assert settings.reference_period == -1
        return (
            pd.DataFrame({"coefficient": [0.1]}),
            pd.DataFrame({"p_value": [0.2]}),
            None,
        )

    def plot_event(frame: pd.DataFrame, path: Path, *, title: str) -> None:
        assert title == "Neighbor-route spillover: log_spillover_average_fare"
        path.write_bytes(b"plot")

    def estimate_drop_event(
        panel: pd.DataFrame, outcome: str, settings: EventStudySettings
    ) -> pd.DataFrame:
        assert panel is spillover
        return pd.DataFrame({"post_effect": [0.1]})

    def unselected_stability(
        panel: pd.DataFrame, outcome: str, settings: EventStudySettings
    ) -> pd.DataFrame:
        raise AssertionError("Unselected stability check ran")

    def unselected_summary(frame: pd.DataFrame) -> pd.DataFrame:
        raise AssertionError("Unselected stability summary ran")

    def unselected_plot(frame: pd.DataFrame, path: Path, *, title: str) -> None:
        raise AssertionError("Unselected stability plot ran")

    def build_spillover(market_panel: Path, matched_pairs: Path) -> pd.DataFrame:
        return spillover

    return RobustnessDependencies(
        read_stacked=read_stacked,
        estimate_event=estimate_event,
        plot_event=plot_event,
        estimate_drop_event=estimate_drop_event,
        estimate_stability=unselected_stability,
        summarize_stability=unselected_summary,
        plot_stability=unselected_plot,
        build_spillover=build_spillover,
    )


@pytest.fixture
def spillover_options(tmp_path: Path) -> RobustnessOptions:
    return RobustnessOptions(
        checks=(RobustnessCheck.SPILLOVER,),
        outcomes=("log_average_fare",),
        spillover_outcomes=("log_spillover_average_fare",),
        output_dir=tmp_path,
    )


def test_spillover_skips_unselected_direct_checks(
    spillover_options: RobustnessOptions,
    spillover_dependencies: RobustnessDependencies,
) -> None:
    manifest = run_robustness_checks(spillover_options, spillover_dependencies)
    assert manifest["checks"] == ["spillover"]
    files = manifest["files"]
    assert isinstance(files, list)
    assert len(files) == 5
    assert {path.name for path in spillover_options.output_dir.iterdir()} == {
        "spillover_event_study_panel.csv",
        "spillover_event_study_log_spillover_average_fare.png",
        "spillover_event_study_coefficients.csv",
        "spillover_parallel_trends_tests.csv",
        "spillover_post_effects.csv",
    }


def test_all_expands_without_running_on_construction() -> None:
    options = RobustnessOptions(checks=(RobustnessCheck.ALL,))
    assert len(options.planned_checks) == 5
    assert RobustnessCheck.ALL not in options.planned_checks
