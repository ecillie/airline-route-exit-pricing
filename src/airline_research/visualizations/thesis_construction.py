"""The thesis's figures: parallel trends, passengers by quarter and the event study."""

from pathlib import Path

import pandas as pd

from ..util.parquet_tables import read_table
from ..util.paths import cleaned_dir, models_dir

_TOPIC = "thesis_construction"
# Figures 4.1 and 5.1 mark the last quarter before Frontier's exit, not the exit quarter.
_MARKED_QUARTER = "2022-Q3"


def write_thesis_figures(
    figures_dir: Path,
    *,
    cleaned_base_dir: Path | None = None,
    models_base_dir: Path | None = None,
) -> tuple[Path, ...]:
    """Draw the three thesis figures under ``figures_dir`` and return their paths.

    The cleaned tables are read under ``cleaned_base_dir``, which defaults to
    ``cleaned_dir()``, and the event study under ``models_base_dir``, which defaults to
    ``models_dir()``. A missing table raises ``FileNotFoundError`` and nothing is written.
    """
    cleaned = cleaned_dir() if cleaned_base_dir is None else cleaned_base_dir
    models = models_dir() if models_base_dir is None else models_base_dir
    rows = read_table(_TOPIC, "route_carrier_quarters", base_dir=cleaned)
    passengers = read_table(_TOPIC, "passengers_by_quarter", base_dir=cleaned)
    event_study = read_table(_TOPIC, "event_study", base_dir=models)

    figures_dir.mkdir(parents=True, exist_ok=True)
    paths = tuple(
        figures_dir / f"{name}.png"
        for name in ("parallel_trends", "passengers_by_quarter", "event_study")
    )
    _plot_parallel_trends(rows, paths[0])
    _plot_passengers(passengers, paths[1])
    _plot_event_study(event_study, paths[2])
    return paths


def _quarter_labels(frame: pd.DataFrame) -> pd.Series:
    return frame["year"].astype(str) + "-Q" + frame["quarter"].astype(str)


def _label_quarters(axis, labels: list[str]) -> None:
    axis.set_xticks(range(len(labels)), labels, rotation=45)
    axis.set_xlabel("Time")
    axis.axvline(labels.index(_MARKED_QUARTER), color="red", linestyle=":", label="Frontier Exit")
    axis.grid(alpha=0.25)


def _plot_parallel_trends(rows: pd.DataFrame, output_path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    means = (
        rows.assign(label=_quarter_labels(rows))
        .groupby(["label", "treatment"])["log_average_fare"]
        .mean()
        .unstack("treatment")
    )
    x = range(len(means))
    figure, axis = plt.subplots(figsize=(11, 5))
    axis.plot(x, means[0], "o-", color="gray", label="Control (Other Routes)")
    axis.plot(x, means[1], "x--", color="blue", label="Treated (Frontier Routes)")
    _label_quarters(axis, list(means.index))
    axis.set_ylabel("Log Average Fare")
    axis.set_title("Test for Parallel Trends: Log Fares")
    axis.legend(loc="upper left")
    figure.tight_layout()
    figure.savefig(output_path, dpi=180)
    plt.close(figure)


def _plot_passengers(passengers: pd.DataFrame, output_path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    totals = passengers.assign(label=_quarter_labels(passengers)).pivot(
        index="label", columns="group", values="passengers"
    )
    x = range(len(totals))
    figure, axis = plt.subplots(figsize=(11, 5))
    axis.plot(x, totals["ALB"], "o-", color="green", label="ALB")
    axis.plot(x, totals["SYR"], "o-", color="blue", label="SYR")
    _label_quarters(axis, list(totals.index))
    axis.set_ylabel("ALB / SYR Passengers")
    # The national total is several orders of magnitude larger, so it has its own scale.
    national = axis.twinx()
    national.plot(x, totals["National"], "--", color="gray", label="National Market Trend")
    national.set_ylabel("National Market (Total Passengers)", color="gray")
    axis.set_title("ALB vs SYR vs National Market Trends")
    handles, labels = axis.get_legend_handles_labels()
    national_handles, national_labels = national.get_legend_handles_labels()
    axis.legend(handles + national_handles, labels + national_labels, loc="upper left")
    figure.tight_layout()
    figure.savefig(output_path, dpi=180)
    plt.close(figure)


def _plot_event_study(event_study: pd.DataFrame, output_path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    columns = ["event_time", "coefficient", "ci_lower", "ci_upper"]
    # Controls have no event time. The reference quarter has no row and is zero.
    quarters = event_study[columns].dropna(subset=["event_time"])
    reference = pd.DataFrame([dict.fromkeys(columns, 0.0)])
    points = pd.concat([quarters, reference]).sort_values("event_time")
    figure, axis = plt.subplots(figsize=(8, 5))
    axis.fill_between(
        points["event_time"], points["ci_lower"], points["ci_upper"], color="#1f77b4", alpha=0.2
    )
    axis.plot(points["event_time"], points["coefficient"], "o-", color="#1f77b4")
    axis.axhline(0, color="#1f77b4", linestyle="--")
    axis.axvline(0, color="#1f77b4", linestyle="--")
    axis.set_xlabel("Event time (0 = last pre-treatment period)")
    axis.set_ylabel("Effect on log average fare")
    axis.set_title("Event Study DiD: Syracuse–Albany")
    figure.tight_layout()
    figure.savefig(output_path, dpi=180)
    plt.close(figure)
