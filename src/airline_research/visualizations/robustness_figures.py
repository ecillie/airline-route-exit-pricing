"""Figures for the ULCC robustness checks."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ..util.parquet_tables import read_table
from ..util.paths import models_dir, outputs_dir


def plot_event_study(coefficients: pd.DataFrame, output_path: Path, *, title: str) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ordered = coefficients.sort_values("event_time")
    x = ordered["event_time"].to_numpy()
    y = ordered["coefficient"].to_numpy()
    lower = ordered["ci_lower"].to_numpy()
    upper = ordered["ci_upper"].to_numpy()
    figure, axis = plt.subplots(figsize=(8, 5))
    axis.errorbar(
        x,
        y,
        yerr=np.vstack([y - lower, upper - y]),
        fmt="o-",
        capsize=3,
        color="#1f5a94",
    )
    axis.axhline(0, color="black", linewidth=1)
    axis.axvline(-0.5, color="#9b2c2c", linestyle="--", linewidth=1)
    axis.set_xlabel("Quarters relative to ULCC exit")
    axis.set_ylabel("Estimated treatment effect")
    axis.set_title(title)
    axis.grid(axis="y", alpha=0.25)
    figure.tight_layout()
    figure.savefig(output_path, dpi=180)
    plt.close(figure)


def plot_specification_stability(results: pd.DataFrame, output_path: Path, *, title: str) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ordered = results.sort_values("specification_number")
    x = ordered["specification_number"].to_numpy()
    y = ordered["coefficient"].to_numpy()
    lower = ordered["ci_lower"].to_numpy()
    upper = ordered["ci_upper"].to_numpy()
    labels = [
        f"{number}. {name.replace('_', ' ')}"
        for number, name in zip(x, ordered["specification"], strict=True)
    ]
    figure, axis = plt.subplots(figsize=(11, 6))
    axis.errorbar(
        x,
        y,
        yerr=np.vstack([y - lower, upper - y]),
        fmt="o",
        capsize=4,
        color="#1f5a94",
    )
    axis.axhline(0, color="black", linewidth=1)
    axis.set_xticks(x, labels, rotation=35, ha="right")
    axis.set_xlabel("Regression specification")
    axis.set_ylabel("Estimated treatment effect")
    axis.set_title(title)
    axis.grid(axis="y", alpha=0.25)
    figure.tight_layout()
    figure.savefig(output_path, dpi=180)
    plt.close(figure)


@dataclass(slots=True, frozen=True)
class RedrawnFigures:
    written: tuple[Path, ...]
    skipped: tuple[str, ...]


def redraw_robustness_figures(
    *, models_base_dir: Path | None = None, figures_dir: Path | None = None
) -> RedrawnFigures:
    """Draw the figures of the saved robustness tables again, without running any check.

    ``skipped`` names each figure table that is absent.
    """
    ulcc_dir = (models_base_dir or models_dir()) / "ulcc"
    checks_dir = ulcc_dir / "robustness_checks"
    figures_dir = figures_dir or outputs_dir() / "ulcc" / "robustness_checks"
    written: list[Path] = []
    skipped: list[str] = []

    for table, stem, title in (
        ("event_study_coefficients", "event_study", "ULCC exit event study"),
        (
            "spillover_event_study_coefficients",
            "spillover_event_study",
            "Neighbor-route spillover",
        ),
    ):
        try:
            coefficients = read_table(checks_dir.name, table, base_dir=ulcc_dir)
        except FileNotFoundError:
            skipped.append(table)
            continue
        figures_dir.mkdir(parents=True, exist_ok=True)
        for outcome, rows in coefficients.groupby("outcome", sort=False):
            path = figures_dir / f"{stem}_{outcome}.png"
            plot_event_study(rows, path, title=f"{title}: {outcome}")
            written.append(path)

    topic = "specification_stability"
    prefix = f"{topic}_"
    tables = sorted(
        path.stem
        for path in (checks_dir / topic).glob(f"{prefix}*.parquet")
        if path.stem != f"{prefix}summary"
    )
    if not tables:
        skipped.append(f"{topic}/{prefix}*")
    for table in tables:
        path = figures_dir / topic / f"{table}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        plot_specification_stability(
            read_table(topic, table, base_dir=checks_dir),
            path,
            title=f"ULCC exit specification stability: {table.removeprefix(prefix)}",
        )
        written.append(path)

    return RedrawnFigures(written=tuple(written), skipped=tuple(skipped))
