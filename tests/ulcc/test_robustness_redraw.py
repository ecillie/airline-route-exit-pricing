"""Saved robustness tables redraw the figures that the checks drew."""

from pathlib import Path

import pandas as pd
import pytest

from airline_research.ulcc.robustness_checks.domain import RobustnessCheck, RobustnessOptions
from airline_research.ulcc.robustness_checks.use_cases import (
    RobustnessDependencies,
    run_robustness_checks,
)
from airline_research.util import paths
from airline_research.visualizations import robustness_figures
from airline_research.visualizations.robustness_figures import redraw_robustness_figures

OUTCOMES = ("log_average_fare", "log1p_seats")
SPILLOVER_OUTCOMES = ("log_spillover_average_fare", "log1p_spillover_seats")


def estimates(outcome):
    """Numbers that differ between outcomes, so a figure drawn from the wrong rows shows."""
    base = float(len(outcome))
    return {
        "outcome": [outcome] * 2,
        "coefficient": [base, base + 1],
        "ci_lower": [base - 1, base],
        "ci_upper": [base + 1, base + 2],
    }


def coefficients(_, outcome, __):
    frame = pd.DataFrame({**estimates(outcome), "event_time": [-2, 0]})
    return frame, pd.DataFrame({"outcome": [outcome]}), None


def stability(_, outcome, __):
    return pd.DataFrame(
        {**estimates(outcome), "specification_number": [1, 2], "specification": ["a_b", "c_d"]}
    )


@pytest.fixture
def drawn(monkeypatch):
    """Record each figure's path, title and rows while still drawing it."""
    figures = {}

    def recorder(kind, plot):
        def record(rows, path, *, title):
            figures[path] = (kind, title, rows.reset_index(drop=True))
            plot(rows, path, title=title)

        return record

    for name in ("plot_event_study", "plot_specification_stability"):
        monkeypatch.setattr(
            robustness_figures, name, recorder(name, getattr(robustness_figures, name))
        )
    return figures


def run_checks(base_dir, figures_dir, *checks):
    def table(*_):
        return pd.DataFrame({"value": [1]})

    run_robustness_checks(
        RobustnessOptions(
            checks=checks,
            base_dir=base_dir,
            figures_dir=figures_dir,
            outcomes=OUTCOMES,
            spillover_outcomes=SPILLOVER_OUTCOMES,
        ),
        RobustnessDependencies(
            read_stacked=table,
            estimate_event=coefficients,
            plot_event=robustness_figures.plot_event_study,
            estimate_drop_event=table,
            estimate_stability=stability,
            summarize_stability=table,
            plot_stability=robustness_figures.plot_specification_stability,
            build_spillover=table,
        ),
    )


def test_redraws_every_figure_the_checks_drew(tmp_path, drawn):
    run_checks(tmp_path / "models", tmp_path / "first", RobustnessCheck.ALL)
    # The checks draw inside a staging folder before publishing under the same names.
    first = {
        Path(*path.relative_to(tmp_path / "first").parts[1:]): figure
        for path, figure in drawn.items()
    }
    published = (tmp_path / "first").rglob("*.png")
    assert set(first) == {path.relative_to(tmp_path / "first") for path in published}
    drawn.clear()

    result = redraw_robustness_figures(
        models_base_dir=tmp_path / "models", figures_dir=tmp_path / "again"
    )

    again = {path.relative_to(tmp_path / "again"): figure for path, figure in drawn.items()}
    assert len(first) == 6
    assert again.keys() == first.keys()
    for path, (kind, title, rows) in first.items():
        assert again[path][:2] == (kind, title)
        pd.testing.assert_frame_equal(again[path][2], rows)
    assert sorted(result.written) == sorted(drawn)
    assert all(path.stat().st_size > 0 for path in result.written)
    assert result.skipped == ()


@pytest.mark.parametrize(
    ("check", "written", "skipped"),
    [
        (
            RobustnessCheck.EVENT_STUDY,
            {f"event_study_{outcome}.png" for outcome in OUTCOMES},
            {
                "spillover_event_study_coefficients",
                "specification_stability/specification_stability_*",
            },
        ),
        (
            RobustnessCheck.SPECIFICATION_STABILITY,
            {f"specification_stability_{outcome}.png" for outcome in OUTCOMES},
            {"event_study_coefficients", "spillover_event_study_coefficients"},
        ),
        (
            RobustnessCheck.DROP_EVENT,
            set(),
            {
                "event_study_coefficients",
                "spillover_event_study_coefficients",
                "specification_stability/specification_stability_*",
            },
        ),
    ],
)
def test_reports_absent_figure_tables_as_skipped(tmp_path, check, written, skipped):
    run_checks(tmp_path / "models", tmp_path / "first", check)

    result = redraw_robustness_figures(
        models_base_dir=tmp_path / "models", figures_dir=tmp_path / "again"
    )

    assert {path.name for path in result.written} == written
    assert set(result.skipped) == skipped


def test_reads_models_and_writes_outputs_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)
    run_checks(tmp_path / "data" / "models", tmp_path / "first", RobustnessCheck.EVENT_STUDY)

    result = redraw_robustness_figures()

    folder = tmp_path / "outputs" / "ulcc" / "robustness_checks"
    assert set(result.written) == {folder / f"event_study_{outcome}.png" for outcome in OUTCOMES}
