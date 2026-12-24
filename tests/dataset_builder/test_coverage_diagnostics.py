"""The final build's coverage tables are sheets of one workbook under outputs/."""

import json

import pandas as pd
import pytest

from airline_research.dataset_builder import final_pipeline
from airline_research.dataset_builder.commands import domain
from airline_research.util import paths

SHEETS = [
    "merge_coverage_by_carrier",
    "merge_coverage_by_quarter",
    "affected_observations",
    "affected_event_summary",
]

# (route, carrier, year, quarter, affected, t100_matched, db1b_in_coverage, db1b_matched,
#  departures, db1b_passengers)
ROWS = (
    ("AUS-BOS", "AA", 2025, 1, 1, 1, 1, 1, 10, 100),
    ("AUS-BOS", "AA", 2025, 2, 1, 0, 1, 0, 20, 0),
    ("DEN-SLC", "AA", 2025, 2, 0, 1, 1, 1, 30, 300),
    ("DEN-SLC", "ZZ", 2025, 3, 1, 1, 0, 0, 40, 0),
)


def flight_rows():
    flights = pd.DataFrame(
        ROWS,
        columns=[
            "route",
            "carrier",
            "year",
            "quarter",
            "affected",
            "t100_matched",
            "db1b_in_coverage",
            "db1b_matched",
            "departures",
            "db1b_passengers",
        ],
    )
    return flights.assign(
        airport_1=flights["route"].str[:3],
        airport_2=flights["route"].str[4:],
        year_quarter=flights["year"].astype(str) + "Q" + flights["quarter"].astype(str),
        is_carrier_type_classified=1,
        t100_attribution_method="direct",
    )


@pytest.fixture
def root(tmp_path, monkeypatch):
    for module in (paths, domain, final_pipeline):
        monkeypatch.setattr(module, "default_project_root", lambda: tmp_path)
    monkeypatch.setattr(final_pipeline, "flight_pipeline", lambda raw_data_dir: flight_rows())
    monkeypatch.setattr(final_pipeline, "match_flights_exit", lambda flights: flights)
    monkeypatch.setattr(final_pipeline, "add_carrier_type", lambda flights, score_path: flights)
    return tmp_path


def assert_outputs(folder):
    assert sorted(path.name for path in folder.iterdir()) == [
        "coverage_diagnostics.xlsx",
        "diagnostics.json",
    ]
    assert json.loads((folder / "diagnostics.json").read_text())["rows"] == len(ROWS)


def read_sheets(folder):
    return pd.read_excel(folder / "coverage_diagnostics.xlsx", sheet_name=None)


def test_each_sheet_holds_its_own_coverage_table(tmp_path):
    final_pipeline.write_diagnostics(flight_rows(), tmp_path)

    assert_outputs(tmp_path)
    sheets = read_sheets(tmp_path)
    assert list(sheets) == SHEETS

    by_carrier = sheets["merge_coverage_by_carrier"]
    assert by_carrier["carrier"].tolist() == ["AA", "ZZ"]
    assert by_carrier["observations"].tolist() == [3, 1]
    assert by_carrier["affected_rows"].tolist() == [2, 1]
    assert by_carrier["affected_rows_with_fare"].tolist() == [1, 0]
    assert by_carrier["db1b_match_rate_in_coverage"].iloc[0] == pytest.approx(2 / 3)
    assert pd.isna(by_carrier["db1b_match_rate_in_coverage"].iloc[1])

    by_quarter = sheets["merge_coverage_by_quarter"]
    assert by_quarter[["year", "quarter", "observations"]].to_numpy().tolist() == [
        [2025, 1, 1],
        [2025, 2, 2],
        [2025, 3, 1],
    ]

    affected = sheets["affected_observations"]
    pd.testing.assert_frame_equal(
        affected, flight_rows().loc[lambda rows: rows["affected"].eq(1)].reset_index(drop=True)
    )

    events = sheets["affected_event_summary"]
    assert events[["route", "carrier"]].to_numpy().tolist() == [
        ["AUS-BOS", "AA"],
        ["DEN-SLC", "ZZ"],
    ]
    assert events["first_affected_quarter"].tolist() == ["2025Q1", "2025Q3"]
    assert events["last_affected_quarter"].tolist() == ["2025Q2", "2025Q3"]
    assert events["affected_observations"].tolist() == [2, 1]
    assert events["affected_departures"].tolist() == [30, 40]
    assert events["affected_db1b_passengers"].tolist() == [100, 0]


def test_no_affected_rows_still_writes_every_sheet_with_headers(tmp_path):
    final_pipeline.write_diagnostics(flight_rows().assign(affected=0), tmp_path)

    sheets = read_sheets(tmp_path)
    assert list(sheets) == SHEETS
    assert sheets["affected_observations"].empty
    assert "route" in sheets["affected_observations"]
    assert sheets["affected_event_summary"].empty
    assert "affected_departures" in sheets["affected_event_summary"]


@pytest.mark.parametrize(
    "build",
    [
        lambda: final_pipeline.main([]),
        lambda: final_pipeline.final_pipeline(),
        lambda: final_pipeline.write_diagnostics(flight_rows()),
    ],
    ids=["command", "final_pipeline", "write_diagnostics"],
)
def test_default_diagnostics_go_under_outputs(root, build):
    build()

    assert_outputs(root / "outputs" / "dataset_builder")
    assert not (root / "output").exists()


def test_diagnostics_dir_flag_overrides_the_default(root):
    final_pipeline.main(["--diagnostics-dir", str(root / "elsewhere")])

    assert_outputs(root / "elsewhere")
    assert not (root / "outputs" / "dataset_builder").exists()


def test_a_table_too_long_for_a_sheet_fails_without_a_workbook(tmp_path, monkeypatch):
    # Four rows below a header need five sheet rows.
    monkeypatch.setattr(final_pipeline, "EXCEL_MAX_ROWS", len(ROWS))

    with pytest.raises(ValueError, match="affected_observations has 4 rows"):
        final_pipeline.write_diagnostics(flight_rows().assign(affected=1), tmp_path)

    assert list(tmp_path.iterdir()) == []
