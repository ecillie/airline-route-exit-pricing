"""Figures for the ULCC robustness checks."""

from pathlib import Path

import numpy as np
import pandas as pd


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
