"""The thesis robustness checks over a made-up thesis table."""

import numpy as np
import pandas as pd
import pytest
import statsmodels.formula.api as smf

from airline_research.robustness import thesis_construction as checks
from airline_research.util.parquet_tables import read_table, write_table

TOPIC = "thesis_construction"
# Each quarter's place relative to 2022Q3, the reference.
EVENT_TIMES = {
    "2021Q4": -3,
    "2022Q1": -2,
    "2022Q2": -1,
    "2022Q3": 0,
    "2022Q4": 1,
    "2023Q1": 2,
    "2023Q2": 3,
    "2023Q3": 4,
    "2023Q4": 5,
}
CONTROLS = ["log_passengers", "supply_passengers", "distance"]
NUMBERS = [f"({n})" for n in range(1, 10)]


def made_up_rows():
    """Ten routes over nine quarters, two carriers, with a large effect planted in 2023Q2."""
    random = np.random.default_rng(11)
    routes = [(a, b) for a in ("ALB", "SYR") for b in ("DEN", "MCO")]
    routes += [(b, a) for a, b in routes] + [("ALB", "SYR"), ("SYR", "ALB")]
    rows = []
    for number, quarter in enumerate(EVENT_TIMES):
        for origin, dest in routes:
            # One carrier misses a quarter, so the panel is unbalanced.
            carriers = ("AA",) if (origin, number) == ("DEN", 2) else ("AA", "F9")
            for carrier in carriers:
                treatment = int("ALB" in (origin, dest))
                post = int(quarter >= "2022Q4")
                rows.append(
                    {
                        "year": int(quarter[:4]),
                        "quarter": int(quarter[-1]),
                        "origin": origin,
                        "dest": dest,
                        "carrier": carrier,
                        "treatment": treatment,
                        "post": post,
                        "treatment_post": treatment * post,
                        "gdp_growth": 0.012 + 0.0029 * (number % 4),
                        "jet_fuel_price": 233.44 + 23.3 * number,
                        "planted": 2.0 * treatment * (quarter == "2023Q2"),
                    }
                )
    frame = pd.DataFrame(rows)
    size = len(frame)
    frame["log_passengers"] = random.uniform(0, 10, size)
    frame["supply_passengers"] = random.uniform(0, 20000, size)
    frame["distance"] = random.uniform(1000, 5000, size)
    noise = random.normal(0, 0.1, size)
    frame["log_average_fare"] = 5 + frame.pop("planted") + noise
    return frame


@pytest.fixture
def folders(monkeypatch, tmp_path):
    monkeypatch.setattr(checks, "cleaned_dir", lambda: tmp_path / "cleaned")
    monkeypatch.setattr(checks, "models_dir", lambda: tmp_path / "models")
    monkeypatch.setattr(checks, "outputs_dir", lambda: tmp_path / "outputs")
    return tmp_path


def run(folders, rows):
    write_table(rows, TOPIC, "route_carrier_quarters", base_dir=folders / "cleaned")
    return checks.run_thesis_construction_checks()


def saved(folders, table):
    return read_table(TOPIC, table, base_dir=folders / "models")


def dummy_ols(rows):
    """The event study as route-clustered OLS with a dummy for every route and quarter."""
    data = rows.assign(
        route=rows["origin"] + rows["dest"],
        time=rows["year"].astype(str) + "Q" + rows["quarter"].astype(str),
    )
    names = []
    for quarter, event_time in EVENT_TIMES.items():
        if event_time != 0:
            names.append(f"q{quarter}")
            data[names[-1]] = data["treatment"] * (data["time"] == quarter)
    formula = f"log_average_fare ~ {' + '.join([*names, *CONTROLS])} + C(route) + C(time)"
    return smf.ols(formula, data).fit(cov_type="cluster", cov_kwds={"groups": data["route"]})


def test_the_event_study_codes_each_quarter_against_2022q3(folders):
    rows = made_up_rows()

    paths = run(folders, rows)

    table = saved(folders, "event_study")
    assert paths["event_study"] == folders / "models" / TOPIC / "event_study.parquet"
    by_quarter = table.dropna(subset="quarter").set_index("quarter")
    assert by_quarter["event_time"].to_dict() == {q: t for q, t in EVENT_TIMES.items() if t != 0}
    # GDP growth and the fuel price are absorbed, so they have no row.
    assert list(table.loc[table["quarter"].isna(), "term"]) == CONTROLS
    assert set(table["n_observations"]) == {len(rows)}

    expected = dummy_ols(rows)
    terms = [f"q{quarter}" for quarter in by_quarter.index] + CONTROLS
    actual = pd.concat([by_quarter, table.set_index("term").loc[CONTROLS]])
    np.testing.assert_allclose(actual["coefficient"], expected.params[terms], rtol=1e-6)
    # Both cluster by route, so their errors differ only by one small-sample factor.
    ratios = actual["std_error"].to_numpy() / expected.bse[terms].to_numpy()
    np.testing.assert_allclose(ratios, ratios[0], rtol=1e-6)
    assert by_quarter["coefficient"].idxmax() == "2023Q2"
    np.testing.assert_allclose(table["ci_upper"] - table["coefficient"], 1.96 * table["std_error"])
    np.testing.assert_allclose(table["coefficient"] - table["ci_lower"], 1.96 * table["std_error"])

    latex = paths["event_study_latex"]
    assert latex == folders / "outputs" / TOPIC / "event_study.tex"
    text = latex.read_text(encoding="utf-8")
    assert all(f"Event t $-$ {n} &" in text for n in (1, 2, 3))
    assert all(f"Event t + {n} &" in text for n in (1, 2, 3, 4, 5))
    assert f"Observations & {len(rows)}" in text


def test_the_nine_columns_leave_out_2022q4(folders):
    rows = made_up_rows()

    paths = run(folders, rows)

    kept = rows[(rows["year"] != 2022) | (rows["quarter"] != 4)]
    table = saved(folders, "model_columns_without_2022q4")
    assert list(table["column"].unique()) == NUMBERS
    assert set(table["n_observations"]) == {len(kept)}
    assert not table["term"].str.contains("2022Q4").any()
    first = table[table["column"] == "(1)"].set_index("term")["coefficient"]
    design = np.column_stack(
        [np.ones(len(kept)), kept[["treatment", "post", "treatment_post"]].to_numpy()]
    )
    by_hand = np.linalg.lstsq(design, kept["log_average_fare"].to_numpy())[0]
    terms = ["Intercept", "treatment", "post", "treatment_post"]
    assert first[terms].to_list() == pytest.approx(list(by_hand))
    text = paths["model_columns_without_2022q4_latex"].read_text(encoding="utf-8")
    assert all(number in text for number in NUMBERS)
    assert str(len(kept)) in text


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (lambda rows: rows.assign(year=rows["year"] - 1), "quarters outside"),
        (
            lambda rows: rows[(rows["treatment"] == 0) | (rows["year"] != 2021)],
            "no treated rows in",
        ),
    ],
)
def test_a_table_that_cannot_give_every_quarter_writes_nothing(damage, message, folders):
    with pytest.raises(ValueError, match=message):
        run(folders, damage(made_up_rows()))

    assert not (folders / "models").exists()
    assert not (folders / "outputs").exists()


def test_a_missing_table_names_the_cleaning_command(folders):
    with pytest.raises(FileNotFoundError, match="clean --only thesis_construction"):
        checks.run_thesis_construction_checks()

    assert not (folders / "models").exists()
