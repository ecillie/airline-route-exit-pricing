"""Set the saved thesis results beside the thesis's printed tables, cell by cell.

Run with ``uv run python -m airline_research.models.thesis_construction.compare``.
"""

from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

import pandas as pd

from ...util.parquet_tables import read_table
from ...util.paths import cleaned_dir, models_dir, outputs_dir
from . import thesis_values as thesis
from .estimates import FORMULAS, SUMMARY_VARIABLES, fit_formula, prepare_rows

_TOPIC = "thesis_construction"
_CLEANING_COMMAND = "uv run airline-research clean --only thesis_construction"

_SAME = "same"
_DIFFERS = "DIFFERS"
_MISSING = "missing"
_NOT_SHOWN = "not shown in thesis"
_NOT_IDENTIFIED = ("gdp_growth", "jet_fuel_price")

_TERM_LABELS = {
    "treatment_post": "Treatment x Post",
    "post": "Post Period",
    "treatment": "Treatment Market",
    "log_passengers": "log(Passenger Demand)",
    "supply_passengers": "Passenger Capacity",
    "distance": "Route Distance",
    "gdp_growth": "GDP Growth Rate",
    "jet_fuel_price": "Jet Fuel Price",
    "Intercept": "Constant",
}
_EFFECTS = {
    "Route Fixed Effects": "route",
    "Carrier Fixed Effects": "carrier",
    "Time Fixed Effects": "year_quarter",
}


class _Cell(NamedTuple):
    column: str
    row: str
    thesis: str
    new: str
    mark: str


def write_comparison(
    *,
    cleaned_base_dir: Path | None = None,
    models_base_dir: Path | None = None,
    output_dir: Path | None = None,
) -> Path:
    """Write ``thesis_construction/comparison.md`` under ``output_dir`` and return its path.

    The cleaned table is read under ``cleaned_base_dir``, which defaults to
    ``cleaned_dir()``, and the model and robustness tables under ``models_base_dir``, which
    defaults to ``models_dir()``. ``output_dir`` defaults to ``outputs_dir()``. A value
    matches when it rounds to the printed one and carries the same stars. A model table that
    is not there leaves its cells marked missing; a missing cleaned table raises
    ``FileNotFoundError`` and writes nothing.
    """
    cleaned = cleaned_dir() if cleaned_base_dir is None else cleaned_base_dir
    models = models_dir() if models_base_dir is None else models_base_dir
    cleaned_path = cleaned / _TOPIC / "route_carrier_quarters.parquet"
    if not cleaned_path.is_file():
        raise FileNotFoundError(
            f"Cleaned table {cleaned_path} is missing; create it with `{_CLEANING_COMMAND}`."
        )
    rows = prepare_rows(read_table(_TOPIC, "route_carrier_quarters", base_dir=cleaned))

    absent: list[str] = []

    def saved(name: str) -> pd.DataFrame | None:
        if (models / _TOPIC / f"{name}.parquet").is_file():
            return read_table(_TOPIC, name, base_dir=models)
        absent.append(name)
        return None

    statistics = saved("summary_statistics")
    columns = saved("model_columns")
    event_study = saved("event_study")
    dropped = saved("model_columns_without_2022q4")

    sections = [
        ("Table 3.1: Summary Statistics", _summary_cells(statistics)),
        (
            "Table 5.1: Effect of Frontier Exit on Log Average Fares",
            _column_cells(columns, thesis.TABLE_5_1_TERMS, thesis.TABLE_5_1_FOOT, {}),
        ),
        ("Table 5.2: Event Study", _event_cells(event_study)),
        (
            "Table 5.3: Drop Event Period",
            _column_cells(
                dropped,
                thesis.TABLE_5_3_TERMS,
                thesis.TABLE_5_3_FOOT,
                _adjusted_r_squared(dropped, rows),
            ),
        ),
    ]

    lines = [
        "# Thesis comparison",
        "",
        "Each printed cell of the thesis beside the new value. `same` means the new value "
        "rounds to the printed one with the same stars.",
        "",
        "GDP growth and jet fuel price are not identified: the quarter fixed effects absorb "
        "them, so their values are arbitrary, as is the constant in columns 8 and 9 of "
        "Tables 5.1 and 5.3.",
        "",
        "Table 5.1 prints no Passenger Capacity row, although columns 6 to 9 include it. "
        f"Its new values are listed as `{_NOT_SHOWN}`.",
    ]
    if absent:
        lines += ["", f"Saved tables not found: {', '.join(absent)}."]
    lines += ["", *_sample_lines(rows)]
    for title, cells in sections:
        lines += ["", *_section_lines(title, cells)]

    destination = (outputs_dir() if output_dir is None else output_dir) / _TOPIC
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / "comparison.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _sample_lines(rows: pd.DataFrame) -> list[str]:
    pair = rows[rows["origin"].isin(["ALB", "SYR"]) & rows["dest"].isin(["ALB", "SYR"])]
    pair = pair[pair["origin"] != pair["dest"]]
    present = f"yes, {len(pair)} rows" if len(pair) else "no"
    counts = {
        "Full Sample": len(rows),
        "Treatment Group": int((rows["treatment"] == 1).sum()),
        "Control Group": int((rows["treatment"] == 0).sum()),
    }
    return [
        "## Sample",
        "",
        f"Albany-Syracuse rows in the sample: {present}.",
        "",
        "| Observations | Thesis | New | Mark |",
        "| --- | --- | --- | --- |",
        *(
            f"| {panel} | {printed} | {counts[panel]} | "
            f"{_SAME if str(counts[panel]) == printed else _DIFFERS} |"
            for panel, printed in thesis.OBSERVATIONS.items()
        ),
    ]


def _section_lines(title: str, cells: Iterable[_Cell]) -> list[str]:
    cells = list(cells)
    marks = Counter(cell.mark.split(",")[0] for cell in cells)
    totals = ", ".join(f"{marks[mark]} {mark}" for mark in (_SAME, _DIFFERS, _MISSING))
    return [
        f"## {title}",
        "",
        f"{sum(marks[mark] for mark in (_SAME, _DIFFERS, _MISSING))} printed cells: {totals}.",
        "",
        "| Column | Row | Thesis | New | Mark |",
        "| --- | --- | --- | --- | --- |",
        *(f"| {' | '.join(cell)} |" for cell in cells),
    ]


def _cell(column: str, row: str, printed: str, value: Any, p_value: float = 1.0) -> _Cell:
    """Compare one value with the printed cell, at the printed precision.

    ``p_value`` gives the stars of a coefficient; text, such as "Yes", is compared as it is.
    """
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return _Cell(column, row, printed, _MISSING, _MISSING)
    if isinstance(value, str):
        return _Cell(column, row, printed, value, _SAME if value == printed else _DIFFERS)
    number = printed.rstrip("*")
    text = _format(value, number)
    stars = _stars(p_value)
    same = float(text) == float(number) and stars == printed[len(number) :]
    return _Cell(column, row, printed, text + stars, _SAME if same else _DIFFERS)


def _format(value: float, like: str) -> str:
    """Return ``value`` with as many decimals as the printed number ``like``."""
    mantissa, scientific, _ = like.partition("e")
    decimals = len(mantissa.partition(".")[2])
    return f"{value:.{decimals}{'e' if scientific else 'f'}}"


def _stars(p_value: float) -> str:
    return "*" * sum(p_value < level for level in (0.1, 0.05, 0.01))


def _summary_cells(table: pd.DataFrame | None) -> Iterable[_Cell]:
    found = {} if table is None else table.set_index(["panel", "variable"]).to_dict("index")
    for panel, variables in thesis.TABLE_3_1.items():
        for variable in SUMMARY_VARIABLES:
            values = found.get((panel, variable), {})
            for statistic, printed in zip(thesis.STATISTICS, variables[variable], strict=True):
                label = "N" if statistic == "n" else statistic.upper()
                yield _cell(panel, f"{variable}, {label}", printed, values.get(statistic))


def _column_cells(
    table: pd.DataFrame | None,
    terms: Mapping[str, tuple[str, str]],
    foot: Mapping[str, str],
    adjusted: Mapping[str, float],
) -> Iterable[_Cell]:
    """Yield the cells of Table 5.1 or 5.3 from the saved model columns.

    A saved control that the thesis has no row for is listed after the printed ones.
    """
    found: dict[str, dict[str, dict]] = {}
    if table is not None:
        for record in table.to_dict("records"):
            found.setdefault(record["column"], {})[record["term"]] = record

    for term, (coefficients, errors) in terms.items():
        for column, coefficient, error in zip(
            FORMULAS, coefficients.split(), errors.split(), strict=True
        ):
            if coefficient == "-":
                continue
            record = found.get(column, {}).get(term, {})
            label = _TERM_LABELS[term]
            cells = (
                _cell(
                    column,
                    label,
                    coefficient,
                    record.get("coefficient"),
                    record.get("p_value", 1.0),
                ),
                _cell(column, f"{label}, std. error", error, record.get("std_error")),
            )
            for cell in cells:
                if term in _NOT_IDENTIFIED:
                    cell = cell._replace(mark=f"{cell.mark}, not identified")
                yield cell

    for term in _TERM_LABELS.keys() - terms.keys():
        for column in FORMULAS:
            record = found.get(column, {}).get(term)
            if record is None:
                continue
            value = f"{record['coefficient']:.3f}{_stars(record['p_value'])}"
            label = _TERM_LABELS[term]
            yield _Cell(column, label, "-", value, _NOT_SHOWN)
            yield _Cell(
                column, f"{label}, std. error", "-", f"{record['std_error']:.3f}", _NOT_SHOWN
            )

    for row, printed_values in foot.items():
        for column, printed in zip(FORMULAS, printed_values.split(), strict=True):
            records = found.get(column)
            if records is None:
                value = None
            elif row in _EFFECTS:
                has_effect = any(term.startswith(f"C({_EFFECTS[row]})") for term in records)
                value = "Yes" if has_effect else "No"
            elif row == "Adjusted R2":
                value = adjusted.get(column)
            else:
                first = next(iter(records.values()))
                value = first["n_observations" if row == "Observations" else "r_squared"]
            yield _cell(column, row, printed, value)


def _adjusted_r_squared(table: pd.DataFrame | None, rows: pd.DataFrame) -> dict[str, float]:
    """Return adjusted R² by column of the run without 2022Q4, which does not save it.

    The degrees of freedom come from fitting the cleaned rows again. A column whose saved N
    is not that of the fit was made from other rows and gets no value.
    """
    if table is None:
        return {}
    kept = rows[rows["year_quarter"] != "2022Q4"]
    adjusted = {}
    for key, records in table.groupby("column"):
        column = str(key)
        fit = fit_formula(FORMULAS[column], kept)
        count, r_squared = records[["n_observations", "r_squared"]].iloc[0]
        if count == fit.nobs:
            adjusted[column] = 1 - (1 - r_squared) * (count - 1) / fit.df_resid
    return adjusted


def _event_cells(table: pd.DataFrame | None) -> Iterable[_Cell]:
    records = [] if table is None else table.to_dict("records")
    events = {r["event_time"]: r for r in records if not pd.isna(r["event_time"])}
    controls = {r["term"]: r for r in records if pd.isna(r["event_time"])}
    printed_rows = [
        (f"Event t{time:+d}", values, events.get(time, {}))
        for time, values in thesis.TABLE_5_2_EVENTS.items()
    ] + [
        (_TERM_LABELS[term], values, controls.get(term, {}))
        for term, values in thesis.TABLE_5_2_CONTROLS.items()
    ]
    for label, (coefficient, error, t_stat), record in printed_rows:
        p_value = record.get("p_value", 1.0)
        yield _cell("Coefficient", label, coefficient, record.get("coefficient"), p_value)
        yield _cell("Std. Error", label, error, record.get("std_error"))
        yield _cell("t-stat", label, t_stat, record.get("t_stat"))

    first = records[0] if records else {}
    values = {
        "Observations": first.get("n_observations"),
        "R-squared (Within)": first.get("r_squared_within"),
        # The event study always has both effects.
        "Entity FE": "Yes" if records else None,
        "Time FE": "Yes" if records else None,
    }
    for row, printed in thesis.TABLE_5_2_FOOT.items():
        yield _cell("-", row, printed, values[row])


def main() -> None:
    """Write the comparison report under the project's folders and print its path."""
    try:
        path = write_comparison()
    except (FileNotFoundError, ValueError) as error:
        raise SystemExit(f"{type(error).__name__}: {error}") from None
    print(path)


if __name__ == "__main__":
    main()
