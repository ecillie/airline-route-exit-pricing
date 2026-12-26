"""The comparison report sets saved thesis results beside the printed tables, on made-up data."""

import numpy as np
import pandas as pd
import pytest

from airline_research import robustness
from airline_research.models.thesis_construction import compare
from airline_research.models.thesis_construction import run as run_module
from airline_research.util.parquet_tables import write_table

TOPIC = "thesis_construction"
T31, T51, T52, T53 = "Table 3.1", "Table 5.1", "Table 5.2", "Table 5.3"
# Cells printed in each thesis table, counted on the pages.
PRINTED = {T31: 135, T51: 109, T52: 37, T53: 126}


def made_up_rows():
    """Every route among the airports, both directions, over the nine quarters."""
    random = np.random.default_rng(11)
    quarters = [(2021, 4), *((year, q) for year in (2022, 2023) for q in (1, 2, 3, 4))]
    pairs = [(a, b) for a in ("ALB", "SYR") for b in ("DEN", "MCO")] + [("ALB", "SYR")]
    routes = pairs + [(b, a) for a, b in pairs]
    rows = [
        {
            "year": year,
            "quarter": quarter,
            "origin": origin,
            "dest": dest,
            "carrier": carrier,
            "treatment": int("ALB" in (origin, dest)),
            "post": int((year, quarter) >= (2022, 4)),
            "gdp_growth": 0.01 + 0.002 * (number % 4),
            "jet_fuel_price": 230.0 + 11.0 * number,
        }
        for number, (year, quarter) in enumerate(quarters)
        for origin, dest in routes
        for carrier in ("AA", "F9")
    ]
    frame = pd.DataFrame(rows)
    size = len(frame)
    frame["treatment_post"] = frame["treatment"] * frame["post"]
    frame["log_average_fare"] = 5 + 0.2 * frame["treatment_post"] + random.normal(0, 0.3, size)
    frame["log_passengers"] = random.uniform(0, 10, size)
    frame["supply_passengers"] = random.uniform(0, 20000, size)
    frame["distance"] = random.uniform(1000, 5000, size)
    return frame


def write_cleaned(tmp_path, rows):
    write_table(rows, TOPIC, "route_carrier_quarters", base_dir=tmp_path / "cleaned")


def report(tmp_path):
    return compare.write_comparison(
        cleaned_base_dir=tmp_path / "cleaned",
        models_base_dir=tmp_path / "models",
        output_dir=tmp_path / "outputs",
    ).read_text(encoding="utf-8")


def tables(text):
    """Each section's rows as {(column, row): (thesis, new, mark)}, by the title before ':'."""
    found = {}
    for section in text.split("\n## ")[1:]:
        title, _, body = section.partition("\n")
        cells = [line.strip("| ").split(" | ") for line in body.splitlines() if line[:1] == "|"]
        found[title.split(":")[0]] = {(c[0], c[1]): tuple(c[2:]) for c in cells[2:]}
    return found


def printed_cells(section):
    return {key: cell for key, cell in section.items() if cell[2] != "not shown in thesis"}


def test_with_no_model_tables_every_printed_cell_is_listed_as_missing(tmp_path):
    write_cleaned(tmp_path, made_up_rows())

    text = report(tmp_path)

    sections = tables(text)
    for title, count in PRINTED.items():
        cells = sections[title]
        assert len(cells) == count, title
        assert {mark.split(",")[0] for _, _, mark in cells.values()} == {"missing"}, title
    assert "135 printed cells: 0 same, 0 DIFFERS, 135 missing." in text
    assert "Saved tables not found: summary_statistics, model_columns," in text


def test_the_saved_results_of_the_real_runs_fill_every_printed_cell(tmp_path, monkeypatch):
    checks = robustness.thesis_construction
    monkeypatch.setattr(run_module, "outputs_dir", lambda: tmp_path / "outputs")
    monkeypatch.setattr(checks, "outputs_dir", lambda: tmp_path / "outputs")
    monkeypatch.setattr(checks, "models_dir", lambda: tmp_path / "models")
    write_cleaned(tmp_path, made_up_rows())
    run_module.run_thesis_construction_model(
        cleaned_base_dir=tmp_path / "cleaned", base_dir=tmp_path / "models"
    )
    checks.run_thesis_construction_checks(cleaned_base_dir=tmp_path / "cleaned")

    sections = tables(report(tmp_path))

    for title, count in PRINTED.items():
        cells = printed_cells(sections[title])
        assert len(cells) == count, title
        assert [key for key, cell in cells.items() if cell[1] == "missing"] == [], title
    # The made-up sample has 180 rows, 108 of them on routes touching ALB.
    assert sections["Sample"] == {
        ("Full Sample", "182"): ("180", "DIFFERS"),
        ("Treatment Group", "78"): ("108", "DIFFERS"),
        ("Control Group", "104"): ("72", "DIFFERS"),
    }
    assert sections[T51]["(3)", "Route Fixed Effects"] == ("Yes", "Yes", "same")
    assert sections[T51]["(2)", "Route Fixed Effects"] == ("No", "No", "same")
    assert sections[T53]["(1)", "Observations"] == ("160", "160", "same")
    capacity = sections[T51]["(6)", "Passenger Capacity"]
    assert (capacity[0], capacity[2]) == ("-", "not shown in thesis")
    for column, row in [("(8)", "GDP Growth Rate"), ("(9)", "Jet Fuel Price, std. error")]:
        assert sections[T51][column, row][2].endswith(", not identified")
        assert sections[T53][column, row][2].endswith(", not identified")


def column_table(coefficient, p_value, r_squared=0.9049, n_observations=182):
    return pd.DataFrame(
        {
            "column": "(9)",
            "term": ["treatment_post", "distance"],
            "coefficient": [coefficient, -0.0001],
            "std_error": [0.02049, 0.0],
            "p_value": [p_value, 0.5],
            "n_observations": n_observations,
            "r_squared": r_squared,
        }
    )


@pytest.mark.parametrize(
    ("coefficient", "p_value", "expected"),
    [
        (0.069499, 0.001, ("0.069***", "0.069***", "same")),
        (0.069501, 0.001, ("0.069***", "0.070***", "DIFFERS")),
        (0.069, 0.02, ("0.069***", "0.069**", "DIFFERS")),
    ],
    ids=["rounds-to-printed", "rounds-away", "other-stars"],
)
def test_a_value_matches_when_it_rounds_to_the_printed_one_with_its_stars(
    tmp_path, coefficient, p_value, expected
):
    write_cleaned(tmp_path, made_up_rows())
    write_table(
        column_table(coefficient, p_value), TOPIC, "model_columns", base_dir=tmp_path / "models"
    )

    cells = tables(report(tmp_path))[T51]

    assert cells["(9)", "Treatment x Post"] == expected
    assert cells["(9)", "Treatment x Post, std. error"] == ("0.020", "0.020", "same")
    assert cells["(9)", "Route Distance"] == ("0.000", "-0.000", "same")
    assert cells["(9)", "R2"] == ("0.905", "0.905", "same")
    # A term and a column that were not saved stay listed.
    assert cells["(9)", "Constant"] == ("3.076***", "missing", "missing")
    assert cells["(1)", "Observations"] == ("182", "missing", "missing")


def test_scientific_notation_and_integers_keep_the_printed_precision(tmp_path):
    write_cleaned(tmp_path, made_up_rows())
    event = pd.DataFrame(
        {
            "term": ["supply_passengers"],
            "quarter": pd.Series([None], dtype=object),
            "event_time": [np.nan],
            "coefficient": [3.4749e-05],
            "std_error": [1.296e-05],
            "t_stat": [2.704],
            "p_value": [0.001],
            "n_observations": 182,
            "r_squared_within": 0.14249,
        }
    )
    statistics = pd.DataFrame(
        [
            {
                "panel": "Full Sample",
                "variable": "Seat Capacity",
                "n": 182,
                "mean": 6874.1874,
                "sd": 5644.0,
                "min": 0.0,
                "max": 23850.4,
            }
        ]
    )
    write_table(event, TOPIC, "event_study", base_dir=tmp_path / "models")
    write_table(statistics, TOPIC, "summary_statistics", base_dir=tmp_path / "models")

    sections = tables(report(tmp_path))

    events, summary = sections[T52], sections[T31]
    assert events["Coefficient", "Passenger Capacity"] == ("3.47e-05***", "3.47e-05***", "same")
    assert events["Std. Error", "Passenger Capacity"] == ("1.29e-05", "1.30e-05", "DIFFERS")
    assert events["-", "R-squared (Within)"] == ("0.142", "0.142", "same")
    assert summary["Full Sample", "Seat Capacity, MAX"] == ("23850", "23850", "same")
    assert summary["Full Sample", "Seat Capacity, SD"] == ("5644.717", "5644.000", "DIFFERS")


@pytest.mark.parametrize(
    ("keep_pair", "line"),
    [
        (True, "Albany-Syracuse rows in the sample: yes, 36 rows."),
        (False, "Albany-Syracuse rows in the sample: no."),
    ],
    ids=["present", "absent"],
)
def test_the_report_says_whether_albany_syracuse_is_in_the_sample(tmp_path, keep_pair, line):
    rows = made_up_rows()
    pair = rows["origin"].isin(["ALB", "SYR"]) & rows["dest"].isin(["ALB", "SYR"])
    write_cleaned(tmp_path, rows if keep_pair else rows[~pair].reset_index(drop=True))

    assert line in report(tmp_path)


def test_a_missing_cleaned_table_stops_without_writing(tmp_path):
    with pytest.raises(FileNotFoundError, match="clean --only thesis_construction"):
        report(tmp_path)

    assert not (tmp_path / "outputs").exists()
