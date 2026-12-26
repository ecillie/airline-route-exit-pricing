"""The thesis figures show the series, axes and markers of the thesis's Figures 4.1 to 5.2."""

import pandas as pd
import pytest
from matplotlib.figure import Figure

from airline_research.util.parquet_tables import write_table
from airline_research.visualizations.thesis_construction import write_thesis_figures

TOPIC = "thesis_construction"


def save_tables(cleaned, models):
    # Out of time order, and two treated rows in 2022Q3 so that a mean is needed.
    rows = pd.DataFrame(
        [
            (2022, 4, 0, 5.3),
            (2022, 4, 1, 5.9),
            (2022, 3, 0, 5.0),
            (2022, 3, 1, 5.2),
            (2022, 3, 1, 5.6),
        ],
        columns=["year", "quarter", "treatment", "log_average_fare"],
    )
    passengers = pd.DataFrame(
        [
            (2022, 4, "National", 2_000_000),
            (2022, 4, "ALB", 60),
            (2022, 4, "SYR", 70),
            (2022, 3, "SYR", 50),
            (2022, 3, "ALB", 80),
            (2022, 3, "National", 1_000_000),
        ],
        columns=["year", "quarter", "group", "passengers"],
    )
    # Terms as the robustness step saves them: no 2022Q3 row, and controls with no time.
    event_study = pd.DataFrame(
        {
            "term": ["treatment_2022Q4", "treatment_2022Q2", "distance"],
            "quarter": pd.Series(["2022Q4", "2022Q2", None], dtype=object),
            "event_time": [1.0, -1.0, float("nan")],
            "coefficient": [0.3, 0.1, 9.0],
            "ci_lower": [0.2, -0.1, 8.0],
            "ci_upper": [0.4, 0.2, 10.0],
        }
    )
    write_table(rows, TOPIC, "route_carrier_quarters", base_dir=cleaned)
    write_table(passengers, TOPIC, "passengers_by_quarter", base_dir=cleaned)
    write_table(event_study, TOPIC, "event_study", base_dir=models)


@pytest.fixture
def drawn(tmp_path, monkeypatch):
    """The written paths and, by file name, each figure as it was saved."""
    figures = {}
    save = Figure.savefig

    def record(figure, path, **kwargs):
        figures[path.name] = figure
        save(figure, path, **kwargs)

    monkeypatch.setattr(Figure, "savefig", record)
    save_tables(tmp_path / "cleaned", tmp_path / "models")
    paths = write_thesis_figures(
        tmp_path / "figures",
        cleaned_base_dir=tmp_path / "cleaned",
        models_base_dir=tmp_path / "models",
    )
    return paths, figures


def series(axis):
    """The y values of each line that has a legend label."""
    return {
        line.get_label(): list(line.get_ydata())
        for line in axis.lines
        if not line.get_label().startswith("_")
    }


def tick_labels(axis):
    return [tick.get_text() for tick in axis.get_xticklabels()]


def test_three_png_files_are_written(drawn, tmp_path):
    paths, _ = drawn

    assert paths == tuple(
        tmp_path / "figures" / name
        for name in ("parallel_trends.png", "passengers_by_quarter.png", "event_study.png")
    )
    assert all(path.read_bytes().startswith(b"\x89PNG") for path in paths)


def test_parallel_trends_plots_the_mean_fare_of_each_group_in_time_order(drawn):
    (axis,) = drawn[1]["parallel_trends.png"].axes

    assert tick_labels(axis) == ["2022-Q3", "2022-Q4"]
    lines = series(axis)
    assert lines["Control (Other Routes)"] == pytest.approx([5.0, 5.3])
    assert lines["Treated (Frontier Routes)"] == pytest.approx([5.4, 5.9])
    # The exit marker stands on 2022Q3, the first quarter here.
    assert list(next(x for x in axis.lines if x.get_label() == "Frontier Exit").get_xdata()) == [
        0,
        0,
    ]


def test_passengers_puts_the_national_total_on_its_own_axis(drawn):
    local, national = drawn[1]["passengers_by_quarter.png"].axes

    assert tick_labels(local) == ["2022-Q3", "2022-Q4"]
    lines = series(local)
    assert lines["ALB"] == [80, 60]
    assert lines["SYR"] == [50, 70]
    assert "Frontier Exit" in lines
    assert series(national) == {"National Market Trend": [1_000_000, 2_000_000]}


def test_event_study_adds_the_zero_reference_and_leaves_out_the_controls(drawn):
    (axis,) = drawn[1]["event_study.png"].axes

    estimates = axis.lines[0]
    assert list(estimates.get_xdata()) == [-1, 0, 1]
    assert list(estimates.get_ydata()) == pytest.approx([0.1, 0.0, 0.3])
    band = axis.collections[0].get_paths()[0].vertices
    assert (band[:, 1].min(), band[:, 1].max()) == pytest.approx((-0.1, 0.4))


def test_a_missing_table_writes_nothing(tmp_path):
    save_tables(tmp_path / "cleaned", tmp_path / "models")
    (tmp_path / "models" / TOPIC / "event_study.parquet").unlink()

    with pytest.raises(FileNotFoundError):
        write_thesis_figures(
            tmp_path / "figures",
            cleaned_base_dir=tmp_path / "cleaned",
            models_base_dir=tmp_path / "models",
        )

    assert not (tmp_path / "figures").exists()
