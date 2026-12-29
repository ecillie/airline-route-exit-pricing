"""Write the thesis model columns and summary statistics from the cleaned thesis table."""

from collections.abc import Mapping
from pathlib import Path

import pandas as pd
from statsmodels.iolib.summary2 import summary_col
from statsmodels.iolib.table import SimpleTable
from statsmodels.regression.linear_model import RegressionResultsWrapper

from ...util.parquet_tables import read_table, write_table
from ...util.paths import cleaned_dir, models_dir, outputs_dir
from .estimates import (
    FORMULAS,
    coefficient_table,
    fit_formula,
    prepare_rows,
    summary_statistics,
)

_TOPIC = "thesis_construction"
_CLEANING_COMMAND = "uv run airline-research clean --only thesis_construction"

# The terms the LaTeX table prints; the fixed-effect dummies are left to the Parquet table.
_SHOWN_TERMS = (
    "treatment_post",
    "post",
    "treatment",
    "log_passengers",
    "supply_passengers",
    "distance",
    "gdp_growth",
    "jet_fuel_price",
    "Intercept",
)
_FOOTNOTE = (
    "Quarter fixed effects absorb GDP growth and jet fuel price, so their coefficients are "
    "not identified. The values shown are what statsmodels returns."
)


def run_thesis_construction_model(
    *, cleaned_base_dir: Path | None = None, base_dir: Path | None = None
) -> dict[str, Path]:
    """Write the nine model columns and Table 3.1, and return the written paths by name.

    The cleaned table is read under ``cleaned_base_dir``, which defaults to
    ``cleaned_dir()``. The Parquet tables are written under ``base_dir``, which defaults to
    ``models_dir()``, and the LaTeX tables under ``outputs_dir() / "thesis_construction"``.
    A missing cleaned table raises ``FileNotFoundError``, and one with no rows, a missing
    column or a blank value raises ``ValueError``; neither writes anything.
    """
    source = cleaned_dir() if cleaned_base_dir is None else cleaned_base_dir
    path = source / _TOPIC / "route_carrier_quarters.parquet"
    if not path.is_file():
        raise FileNotFoundError(
            f"Cleaned table {path} is missing; create it with `{_CLEANING_COMMAND}`."
        )
    rows = prepare_rows(read_table(_TOPIC, "route_carrier_quarters", base_dir=source))
    fits = {name: fit_formula(formula, rows) for name, formula in FORMULAS.items()}
    tables = {
        "model_columns": coefficient_table(fits),
        "summary_statistics": summary_statistics(rows),
    }
    latex = {
        "model_columns": _columns_latex(fits),
        "summary_statistics": _statistics_latex(tables["summary_statistics"]),
    }

    destination = models_dir() if base_dir is None else base_dir
    paths = {
        name: write_table(frame, _TOPIC, name, base_dir=destination)
        for name, frame in tables.items()
    }
    latex_dir = outputs_dir() / _TOPIC
    latex_dir.mkdir(parents=True, exist_ok=True)
    for name, text in latex.items():
        paths[f"{name}_latex"] = latex_dir / f"{name}.tex"
        paths[f"{name}_latex"].write_text(text + "\n", encoding="utf-8")
    return paths


def _columns_latex(fits: Mapping[str, RegressionResultsWrapper]) -> str:
    """Return the nine columns side by side, as in Table 5.1, with the footnote."""

    def has_effect(effect: str):
        return lambda fit: "Yes" if f"C({effect})" in fit.model.formula else "No"

    table = summary_col(
        results=list(fits.values()),
        model_names=list(fits),
        stars=True,
        float_format="%.3f",
        regressor_order=list(_SHOWN_TERMS),
        drop_omitted=True,
        info_dict={
            "Route FE": has_effect("route"),
            "Carrier FE": has_effect("carrier"),
            "Time FE": has_effect("year_quarter"),
            "N": lambda fit: f"{int(fit.nobs)}",
        },
    )
    return f"{table.as_latex()}\n\n\\noindent {_FOOTNOTE}"


def _statistics_latex(statistics: pd.DataFrame) -> str:
    """Return Table 3.1 with one tabular per panel."""
    tabulars = []
    for panel, group in statistics.groupby("panel", sort=False):
        values = group[["mean", "sd", "min", "max"]].to_numpy()
        cells = [
            [str(count), *(f"{value:.3f}" for value in row)]
            for count, row in zip(group["n"], values, strict=True)
        ]
        table = SimpleTable(cells, ["N", "Mean", "SD", "Min", "Max"], list(group["variable"]))
        tabulars.append(f"\\noindent {panel}\n\n{table.as_latex_tabular()}")
    return "\n\n".join(tabulars)
