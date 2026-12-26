"""The thesis model writes the nine columns and Table 3.1 from a made-up thesis table."""

import numpy as np
import pandas as pd
import pytest

from airline_research.models.thesis_construction import run as run_module
from airline_research.models.thesis_construction.run import run_thesis_construction_model
from airline_research.util.parquet_tables import read_table, write_table

TOPIC = "thesis_construction"
NUMBERS = [f"({n})" for n in range(1, 10)]


def made_up_rows():
    """Ten routes and two carriers over nine quarters, with every control varying freely."""
    random = np.random.default_rng(7)
    quarters = [(2021, 4), *((year, q) for year in (2022, 2023) for q in (1, 2, 3, 4))]
    routes = [(a, b) for a in ("ALB", "SYR") for b in ("DEN", "MCO")]
    routes += [(b, a) for a, b in routes] + [("ALB", "SYR"), ("SYR", "ALB")]
    rows = []
    for number, (year, quarter) in enumerate(quarters):
        for origin, dest in routes:
            for carrier in ("AA", "F9"):
                treatment = int("ALB" in (origin, dest))
                post = int((year, quarter) >= (2022, 4))
                rows.append(
                    {
                        "year": year,
                        "quarter": quarter,
                        "origin": origin,
                        "dest": dest,
                        "carrier": carrier,
                        "treatment": treatment,
                        "post": post,
                        "treatment_post": treatment * post,
                        "gdp_growth": 0.01 + 0.002 * (number % 4),
                        "jet_fuel_price": 230.0 + 11.0 * number,
                    }
                )
    frame = pd.DataFrame(rows)
    size = len(frame)
    frame["log_average_fare"] = 5 + 0.2 * frame["treatment_post"] + random.normal(0, 0.3, size)
    frame["log_passengers"] = random.uniform(0, 10, size)
    frame["supply_passengers"] = random.uniform(0, 20000, size)
    frame["distance"] = random.uniform(1000, 5000, size)
    return frame


@pytest.fixture
def outputs(monkeypatch, tmp_path):
    monkeypatch.setattr(run_module, "outputs_dir", lambda: tmp_path / "outputs")
    return tmp_path / "outputs"


def run(tmp_path, rows):
    write_table(rows, TOPIC, "route_carrier_quarters", base_dir=tmp_path / "cleaned")
    return run_thesis_construction_model(
        cleaned_base_dir=tmp_path / "cleaned", base_dir=tmp_path / "models"
    )


def clustered_ols(rows, terms, effects):
    """OLS and route-clustered errors by hand, with a dummy for each effect level."""
    route = rows["origin"] + rows["dest"]
    quarter = rows["year"] * 10 + rows["quarter"]
    levels = {"route": route, "quarter": quarter, "carrier": rows["carrier"]}
    design = pd.concat(
        [
            pd.Series(1.0, index=rows.index, name="constant"),
            rows[terms],
            *(pd.get_dummies(levels[e], prefix=e, drop_first=True) for e in effects),
        ],
        axis=1,
    )
    x = design.to_numpy(dtype=float)
    y = rows["log_average_fare"].to_numpy()
    # Unit-length columns keep the large price and capacity values well conditioned.
    scale = np.linalg.norm(x, axis=0)
    z = x / scale
    bread = np.linalg.inv(z.T @ z)
    beta = bread @ z.T @ y
    residual = y - z @ beta
    scores = [z[route == g].T @ residual[route == g] for g in route.unique()]
    n, k, groups = len(y), z.shape[1], len(scores)
    meat = sum(np.outer(score, score) for score in scores)
    covariance = groups / (groups - 1) * (n - 1) / (n - k) * bread @ meat @ bread
    position = design.columns.get_loc("treatment_post")
    r_squared = 1 - residual @ residual / ((y - y.mean()) @ (y - y.mean()))
    return (
        beta[position] / scale[position],
        np.sqrt(covariance[position, position]) / scale[position],
        r_squared,
    )


ALL_EFFECTS = ["route", "quarter", "carrier"]
# The regressors and fixed effects of the columns whose design has full rank.
FULL_RANK = {
    "(1)": (["treatment", "post", "treatment_post"], []),
    "(2)": (["treatment", "treatment_post"], ["quarter"]),
    "(3)": (["treatment_post"], ["route", "quarter"]),
    "(4)": (["treatment_post"], ALL_EFFECTS),
    "(5)": (["treatment_post", "log_passengers"], ALL_EFFECTS),
    "(6)": (["treatment_post", "log_passengers", "supply_passengers"], ALL_EFFECTS),
    "(7)": (["treatment_post", "log_passengers", "supply_passengers", "distance"], ALL_EFFECTS),
}


@pytest.mark.usefixtures("outputs")
def test_the_nine_columns_match_a_hand_computed_route_clustered_ols(tmp_path):
    rows = made_up_rows()

    paths = run(tmp_path, rows)

    table = read_table(TOPIC, "model_columns", base_dir=tmp_path / "models")
    assert paths["model_columns"] == tmp_path / "models" / TOPIC / "model_columns.parquet"
    assert list(table["column"].unique()) == NUMBERS
    assert set(table["n_observations"]) == {len(rows)}
    main_term = table[table["term"] == "treatment_post"].set_index("column")
    for number, (terms, effects) in FULL_RANK.items():
        coefficient, error, r_squared = clustered_ols(rows, terms, effects)
        actual = main_term.loc[number]
        assert actual["coefficient"] == pytest.approx(coefficient), number
        assert actual["std_error"] == pytest.approx(error), number
        assert actual["r_squared"] == pytest.approx(r_squared), number

    named = table[~table["term"].str.startswith("C(")].groupby("column")["term"].apply(set)
    for number, (terms, _) in FULL_RANK.items():
        assert named[number] == {"Intercept", *terms}, number
    assert named["(8)"] == named["(7)"] | {"gdp_growth"}
    assert named["(9)"] == named["(8)"] | {"jet_fuel_price"}
    # The quarter effects absorb both macro series, so they cannot change the main estimate.
    assert main_term.loc[["(8)", "(9)"], "coefficient"].to_list() == pytest.approx(
        [main_term.loc["(7)", "coefficient"]] * 2
    )


def test_table_3_1_is_saved_for_all_treatment_and_control_rows(tmp_path, outputs):
    rows = made_up_rows()

    paths = run(tmp_path, rows)

    table = read_table(TOPIC, "summary_statistics", base_dir=tmp_path / "models")
    counts = table.groupby("panel", sort=False)["n"].agg(["size", "first"])
    assert counts.to_dict("index") == {
        "Full Sample": {"size": 9, "first": 180},
        "Treatment Group": {"size": 9, "first": 108},
        "Control Group": {"size": 9, "first": 72},
    }
    capacity = table.set_index(["panel", "variable"]).loc[("Control Group", "Seat Capacity")]
    control = rows.loc[rows["treatment"] == 0, "supply_passengers"]
    assert capacity[["mean", "sd", "min", "max"]].to_list() == pytest.approx(
        [control.mean(), control.std(), control.min(), control.max()]
    )
    latex = paths["summary_statistics_latex"]
    assert latex == outputs / TOPIC / "summary_statistics.tex"
    assert f"{control.mean():.3f}" in latex.read_text(encoding="utf-8")


def test_the_latex_columns_footnote_the_unidentified_values(tmp_path, outputs):
    paths = run(tmp_path, made_up_rows())

    assert paths["model_columns_latex"] == outputs / TOPIC / "model_columns.tex"
    text = paths["model_columns_latex"].read_text(encoding="utf-8")
    assert "GDP growth and jet fuel price, so their coefficients are not identified" in text
    assert all(number in text for number in NUMBERS)
    assert r"treatment\_post" in text
    assert "C(route)" not in text


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (lambda rows: rows.drop(columns="distance"), "lacks the columns"),
        (lambda rows: rows.iloc[:0], "no rows"),
        (lambda rows: rows.assign(gdp_growth=np.nan), "blank values"),
    ],
)
def test_an_unusable_table_writes_nothing(damage, message, tmp_path, outputs):
    with pytest.raises(ValueError, match=message):
        run(tmp_path, damage(made_up_rows()))

    assert not (tmp_path / "models").exists()
    assert not outputs.exists()


def test_a_missing_table_names_the_cleaning_command(tmp_path, outputs):
    with pytest.raises(FileNotFoundError, match="clean --only thesis_construction"):
        run_thesis_construction_model(cleaned_base_dir=tmp_path, base_dir=tmp_path / "models")

    assert not (tmp_path / "models").exists()
    assert not outputs.exists()
