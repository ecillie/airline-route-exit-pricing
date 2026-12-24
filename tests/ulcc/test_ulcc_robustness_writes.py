"""A failed check keeps its earlier result files and does not stop the other checks."""

import os
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from airline_research.robustness.ulcc.domain import RobustnessCheck, RobustnessOptions
from airline_research.robustness.ulcc.use_cases import (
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


def fail_on_plot(prefix, plot):
    def plot_unless_prefixed(rows, output_path, *, title):
        if output_path.name.startswith(prefix):
            fail()
        plot(rows, output_path, title=title)

    return plot_unless_prefixed


STACKED_FILES = ("parallel_trends", "event_study", "drop_event", "specification_stability")


@pytest.mark.parametrize(
    ("broken", "failed", "kept"),
    [
        (
            lambda working: replace(working, build_spillover=fail),
            {"spillover": "RuntimeError"},
            ("spillover",),
        ),
        (
            lambda working: replace(
                working, plot_event=fail_on_plot("spillover", working.plot_event)
            ),
            {"spillover": "RuntimeError"},
            ("spillover",),
        ),
        (
            lambda working: replace(working, build_spillover=unwritable),
            {"spillover": "ValueError"},
            ("spillover",),
        ),
        (
            lambda working: replace(
                working, plot_event=fail_on_plot("event_study", working.plot_event)
            ),
            {"event-study": "RuntimeError"},
            ("event_study",),
        ),
        (
            lambda working: replace(working, read_stacked=fail),
            dict.fromkeys(
                ("parallel-trends", "event-study", "drop-event", "specification-stability"),
                "RuntimeError",
            ),
            STACKED_FILES,
        ),
    ],
    ids=["computation", "plot", "table-write", "first-checks-plot", "shared-input"],
)
def test_failed_check_keeps_its_files_while_others_publish(tmp_path, broken, failed, kept):
    options = RobustnessOptions(
        checks=(RobustnessCheck.ALL,), base_dir=tmp_path, figures_dir=tmp_path / "figures"
    )
    first = run_robustness_checks(options, dependencies(1))
    assert first["failed_checks"] == {}
    earlier = contents(tmp_path)

    manifest = run_robustness_checks(options, broken(dependencies(2)))

    later = contents(tmp_path)
    assert later.keys() == earlier.keys()
    unchanged = {path for path in earlier if path.name.startswith(kept)}
    assert unchanged
    assert {path for path in earlier if later[path] == earlier[path]} == unchanged
    assert sorted(manifest["files"]) == sorted(map(str, earlier.keys() - unchanged))
    assert {
        name: cause.split(":")[0] for name, cause in manifest["failed_checks"].items()
    } == failed


def test_failed_publish_restores_the_checks_earlier_files(tmp_path, monkeypatch):
    options = RobustnessOptions(
        checks=(RobustnessCheck.ALL,), base_dir=tmp_path, figures_dir=tmp_path / "figures"
    )
    first = run_robustness_checks(options, dependencies(1))
    published = [Path(file) for file in first["files"]]
    own = [path for path in published if path.name.startswith("event_study")]
    plot, table = own[0], own[-1]
    plot.unlink()  # so that the failing run creates it anew before the table's rename fails
    earlier = contents(tmp_path)
    rename = os.replace

    def fail_on_table(source, target):
        if Path(target) == table:
            raise PermissionError("rename failed")
        rename(source, target)

    monkeypatch.setattr(os, "replace", fail_on_table)

    manifest = run_robustness_checks(options, dependencies(2))

    later = contents(tmp_path)
    others = set(published) - set(own)
    assert later.keys() == earlier.keys()
    assert {path for path in earlier if later[path] == earlier[path]} == set(own) - {plot}
    assert sorted(manifest["files"]) == sorted(map(str, others))
    assert manifest["failed_checks"] == {"event-study": "PermissionError: rename failed"}


def test_failure_is_reported_on_one_line(tmp_path):
    def fail_over_lines(*_):
        raise KeyError("first line\n  second line")

    options = RobustnessOptions(
        checks=(RobustnessCheck.DROP_EVENT,), base_dir=tmp_path, figures_dir=tmp_path / "figures"
    )

    manifest = run_robustness_checks(
        options, replace(dependencies(1), estimate_drop_event=fail_over_lines)
    )

    cause = manifest["failed_checks"]["drop-event"]
    assert cause.startswith("KeyError: ")
    assert "\n" not in cause
    assert manifest["files"] == []
