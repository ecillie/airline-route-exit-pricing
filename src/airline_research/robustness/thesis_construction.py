"""The thesis's robustness checks over the cleaned table: event study and no exit quarter."""

import warnings
from pathlib import Path

import pandas as pd
from linearmodels.panel import PanelOLS
from linearmodels.panel.utility import AbsorbingEffectWarning

from ..models.thesis_construction import (
    FORMULAS,
    coefficient_table,
    fit_formula,
    prepare_rows,
)
from ..models.thesis_construction.run import _columns_latex
from ..util.parquet_tables import read_table, write_table
from ..util.paths import cleaned_dir, models_dir, outputs_dir

_TOPIC = "thesis_construction"
_CLEANING_COMMAND = "uv run airline-research clean --only thesis_construction"

# The quarters of the thesis window, numbered 1 to 9 from 2021Q4 as in the original study.
_QUARTERS = ("2021Q4", *(f"{year}Q{q}" for year in (2022, 2023) for q in (1, 2, 3, 4)))
_EXIT_QUARTER = "2022Q4"
_REFERENCE_NUMBER = _QUARTERS.index("2022Q3") + 1

# The controls of model column 9, in the order Table 5.2 lists them, with its labels.
_CONTROLS = {
    "log_passengers": "log(Passenger Demand)",
    "supply_passengers": "Passenger Capacity",
    "distance": "Route Distance",
    "gdp_growth": "GDP Growth",
    "jet_fuel_price": "Jet Fuel Price",
}
_Z_95 = 1.96


def run_thesis_construction_checks(*, cleaned_base_dir: Path | None = None) -> dict[str, Path]:
    """Write the event study and the nine columns without 2022Q4; return the paths by name.

    The cleaned table is read under ``cleaned_base_dir``, which defaults to
    ``cleaned_dir()``. The Parquet tables are written under
    ``models_dir() / "thesis_construction"`` and the LaTeX tables under
    ``outputs_dir() / "thesis_construction"``. A missing cleaned table raises
    ``FileNotFoundError``; a table the model cannot use, one with a quarter outside 2021Q4
    to 2023Q4, or one lacking treated rows in any of those quarters raises ``ValueError``.
    Neither writes anything.
    """
    source = cleaned_dir() if cleaned_base_dir is None else cleaned_base_dir
    path = source / _TOPIC / "route_carrier_quarters.parquet"
    if not path.is_file():
        raise FileNotFoundError(
            f"Cleaned table {path} is missing; create it with `{_CLEANING_COMMAND}`."
        )
    rows = prepare_rows(read_table(_TOPIC, "route_carrier_quarters", base_dir=source))
    event_study = _event_study(rows)
    kept = rows[rows["year_quarter"] != _EXIT_QUARTER]
    fits = {name: fit_formula(formula, kept) for name, formula in FORMULAS.items()}
    tables = {
        "event_study": event_study,
        "model_columns_without_2022q4": coefficient_table(fits),
    }
    latex = {
        "event_study": _event_study_latex(event_study),
        "model_columns_without_2022q4": _columns_latex(fits),
    }

    paths = {
        name: write_table(frame, _TOPIC, name, base_dir=models_dir())
        for name, frame in tables.items()
    }
    latex_dir = outputs_dir() / _TOPIC
    latex_dir.mkdir(parents=True, exist_ok=True)
    for name, text in latex.items():
        paths[f"{name}_latex"] = latex_dir / f"{name}.tex"
        paths[f"{name}_latex"].write_text(text + "\n", encoding="utf-8")
    return paths


def _event_study(rows: pd.DataFrame) -> pd.DataFrame:
    """Return Table 5.2: one row per treated quarter other than 2022Q3, then per control.

    ``event_time`` counts quarters from 2022Q3; it and ``quarter`` are missing for controls.
    Controls that the route or quarter effects absorb have no row. Errors are clustered by
    route, and several carriers share a route and quarter, so the panel index repeats.
    """
    outside = sorted(set(rows["year_quarter"]) - set(_QUARTERS))
    if outside:
        raise ValueError(f"The thesis table has quarters outside the event study: {outside}")
    treated = rows["treatment"] == 1
    untreated_quarters = [q for q in _QUARTERS if q not in set(rows.loc[treated, "year_quarter"])]
    if untreated_quarters:
        raise ValueError(f"The thesis table has no treated rows in {untreated_quarters}")

    number = rows["year_quarter"].map({q: n for n, q in enumerate(_QUARTERS, start=1)})
    terms = {
        f"treatment_{quarter}": (quarter, n - _REFERENCE_NUMBER)
        for n, quarter in enumerate(_QUARTERS, start=1)
        if n != _REFERENCE_NUMBER
    }
    panel = rows.assign(
        quarter_number=number,
        **{
            term: (treated & (rows["year_quarter"] == quarter)).astype(int)
            for term, (quarter, _) in terms.items()
        },
    ).set_index(["route", "quarter_number"])
    formula = f"log_average_fare ~ {' + '.join([*terms, *_CONTROLS])} + EntityEffects + TimeEffects"
    with warnings.catch_warnings():
        # The quarter effects always absorb GDP growth and the fuel price.
        warnings.simplefilter("ignore", AbsorbingEffectWarning)
        fit = PanelOLS.from_formula(formula, data=panel, drop_absorbed=True).fit(
            cov_type="clustered", cluster_entity=True
        )

    names = list(fit.params.index)
    quarters = [terms.get(name, (None, None)) for name in names]
    estimate = fit.params.to_numpy()
    error = fit.std_errors.to_numpy()
    return pd.DataFrame(
        {
            "term": names,
            "quarter": pd.Series([quarter for quarter, _ in quarters], dtype=object),
            "event_time": pd.Series([time for _, time in quarters], dtype="float64"),
            "coefficient": estimate,
            "std_error": error,
            "t_stat": fit.tstats.to_numpy(),
            "p_value": fit.pvalues.to_numpy(),
            "ci_lower": estimate - _Z_95 * error,
            "ci_upper": estimate + _Z_95 * error,
            "n_observations": int(fit.nobs),
            "r_squared_within": float(fit.rsquared_within),
        }
    )


def _event_study_latex(table: pd.DataFrame) -> str:
    """Return the event study laid out as Table 5.2."""
    lines = [
        r"\begin{tabular}{lrrr}",
        r"\hline",
        r" & Coefficient & Std. Error & t-stat \\",
        r"\hline",
    ]
    for row in table.to_dict("records"):
        if pd.isna(row["quarter"]):
            label = _CONTROLS[row["term"]]
        else:
            time = int(row["event_time"])
            label = f"Event t {'+' if time > 0 else '$-$'} {abs(time)}"
        stars = "*" * sum(row["p_value"] < level for level in (0.1, 0.05, 0.01))
        # Capacity and distance are too small to show at four decimals.
        number = ".2e" if abs(row["coefficient"]) < 0.001 else ".4f"
        lines.append(
            f"{label} & {row['coefficient']:{number}}{stars} & "
            f"({row['std_error']:{number}}) & {row['t_stat']:.2f} \\\\"
        )
    first = table.iloc[0]
    lines += [
        r"\hline",
        rf"Observations & {first['n_observations']} \\",
        rf"R-squared (Within) & {first['r_squared_within']:.3f} \\",
        r"Entity FE & Yes \\",
        r"Time FE & Yes \\",
        r"\hline",
        r"\end{tabular}",
        "",
        r"\noindent Event t is counted from 2022Q3, the last quarter before the exit, which "
        r"is the reference. Standard errors are clustered by route. "
        r"*** $p<0.01$, ** $p<0.05$, * $p<0.10$.",
    ]
    return "\n".join(lines)
