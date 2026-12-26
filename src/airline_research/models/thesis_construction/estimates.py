"""The thesis's nine model columns and Table 3.1 statistics over the cleaned thesis table."""

from collections.abc import Mapping

import pandas as pd
import statsmodels.formula.api as smf
from statsmodels.regression.linear_model import RegressionResultsWrapper

OUTCOME = "log_average_fare"

# The right-hand side of each column of Table 5.1, built up one term at a time.
_COLUMN_3 = "treatment_post + C(route) + C(year_quarter)"
_COLUMN_4 = f"{_COLUMN_3} + C(carrier)"
_COLUMN_5 = f"{_COLUMN_4} + log_passengers"
_COLUMN_6 = f"{_COLUMN_5} + supply_passengers"
_COLUMN_7 = f"{_COLUMN_6} + distance"
_COLUMN_8 = f"{_COLUMN_7} + gdp_growth"
_COLUMN_9 = f"{_COLUMN_8} + jet_fuel_price"

FORMULAS: Mapping[str, str] = {
    f"({number})": f"{OUTCOME} ~ {terms}"
    for number, terms in enumerate(
        (
            "treatment + post + treatment_post",
            "treatment + treatment_post + C(year_quarter)",
            _COLUMN_3,
            _COLUMN_4,
            _COLUMN_5,
            _COLUMN_6,
            _COLUMN_7,
            _COLUMN_8,
            _COLUMN_9,
        ),
        start=1,
    )
}

# Table 3.1's variables, by the label the thesis prints.
SUMMARY_VARIABLES: Mapping[str, str] = {
    "Log Average Fare": OUTCOME,
    "Treatment Route": "treatment",
    "Post Period": "post",
    "Treatment x Post (DiD)": "treatment_post",
    "Log Passengers": "log_passengers",
    "Seat Capacity": "supply_passengers",
    "Route Distance (miles)": "distance",
    "GDP Growth": "gdp_growth",
    "Jet Fuel Price": "jet_fuel_price",
}

INPUT_COLUMNS = ("year", "quarter", "origin", "dest", "carrier", *SUMMARY_VARIABLES.values())


def prepare_rows(rows: pd.DataFrame) -> pd.DataFrame:
    """Return the cleaned rows with the ``route`` and ``year_quarter`` effect columns added.

    A route is directed, such as ``ALB_DEN``. No rows, a missing column or a blank value
    raises ``ValueError``, so that every column is estimated on the same rows.
    """
    missing = [name for name in INPUT_COLUMNS if name not in rows.columns]
    if missing:
        raise ValueError(f"The thesis table lacks the columns {missing}")
    if rows.empty:
        raise ValueError("The thesis table has no rows")
    blank = [name for name in INPUT_COLUMNS if rows[name].isna().any()]
    if blank:
        raise ValueError(f"The thesis table has blank values in {blank}")
    return rows.assign(
        route=rows["origin"] + "_" + rows["dest"],
        year_quarter=rows["year"].astype(str) + "Q" + rows["quarter"].astype(str),
    )


def fit_formula(formula: str, rows: pd.DataFrame) -> RegressionResultsWrapper:
    """Fit ``formula`` by OLS on prepared rows, with standard errors clustered by route."""
    return smf.ols(formula, data=rows).fit(cov_type="cluster", cov_kwds={"groups": rows["route"]})


def coefficient_table(fits: Mapping[str, RegressionResultsWrapper]) -> pd.DataFrame:
    """Return one row per column and term, with that column's N and R²."""
    return pd.concat(
        [
            pd.DataFrame(
                {
                    "column": name,
                    "term": fit.params.index,
                    "coefficient": fit.params.to_numpy(),
                    "std_error": fit.bse.to_numpy(),
                    "p_value": fit.pvalues,
                    "n_observations": int(fit.nobs),
                    "r_squared": fit.rsquared,
                }
            )
            for name, fit in fits.items()
        ],
        ignore_index=True,
    )


def summary_statistics(rows: pd.DataFrame) -> pd.DataFrame:
    """Return Table 3.1: N, mean, SD, min and max for all, treatment and control rows."""
    panels = {
        "Full Sample": rows,
        "Treatment Group": rows[rows["treatment"] == 1],
        "Control Group": rows[rows["treatment"] == 0],
    }
    return pd.DataFrame(
        [
            {
                "panel": panel,
                "variable": label,
                "n": int(group[column].count()),
                "mean": float(group[column].mean()),
                "sd": float(group[column].std()),
                "min": float(group[column].min()),
                "max": float(group[column].max()),
            }
            for panel, group in panels.items()
            for label, column in SUMMARY_VARIABLES.items()
        ]
    )
