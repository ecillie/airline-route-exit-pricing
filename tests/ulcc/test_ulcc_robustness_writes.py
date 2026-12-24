"""A robustness run that fails partway leaves the earlier result files as they were."""

from dataclasses import replace

import pandas as pd
import pytest

from airline_research.ulcc.robustness_checks.domain import RobustnessCheck, RobustnessOptions
from airline_research.ulcc.robustness_checks.use_cases import (
    RobustnessDependencies,
    run_robustness_checks,
)


def dependencies(value):
    """Stand-ins whose tables and plots all carry ``value``."""

    def frame(*_):
        return pd.DataFrame({"value": [value]})

    def plot(_, output_path, *, title):
        output_path.write_text(f"{title} {value}")

    return RobustnessDependencies(
        read_stacked=frame,
        estimate_event=lambda *_: (frame(), frame(), None),
        plot_event=plot,
        estimate_drop_event=frame,
        estimate_stability=frame,
        summarize_stability=frame,
        plot_stability=plot,
        build_spillover=frame,
    )


def contents(folder):
    return {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}


def fail(*_, **__):
    raise RuntimeError("check failed")


def unwritable(*_):
    return pd.DataFrame({"value": pd.Series([1, "a"], dtype=object)})


def fail_on_spillover_plot(plot):
    def plot_event(coefficients, output_path, *, title):
        if output_path.name.startswith("spillover"):
            fail()
        plot(coefficients, output_path, title=title)

    return plot_event


@pytest.mark.parametrize(
    ("broken", "error"),
    [
        (lambda working: replace(working, build_spillover=fail), RuntimeError),
        (
            lambda working: replace(working, plot_event=fail_on_spillover_plot(working.plot_event)),
            RuntimeError,
        ),
        (lambda working: replace(working, build_spillover=unwritable), ValueError),
    ],
    ids=["computation", "plot", "table-write"],
)
def test_failed_run_leaves_earlier_results_unchanged(tmp_path, broken, error):
    options = RobustnessOptions(
        checks=(RobustnessCheck.ALL,), base_dir=tmp_path, figures_dir=tmp_path / "figures"
    )
    run_robustness_checks(options, dependencies(1))
    earlier = contents(tmp_path)
    assert any(path.suffix == ".png" for path in contents(options.figures_dir))

    with pytest.raises(error):
        run_robustness_checks(options, broken(dependencies(2)))

    assert contents(tmp_path) == earlier
