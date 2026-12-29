"""`model --only flight_panel` builds the panel from fixture sources and cleaned tables."""

import json
import shutil
import socket
from unittest.mock import MagicMock

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_volume_storage import FakeFiles

from airline_research import storage
from airline_research.cli import main
from airline_research.ingestion.common.manifest import read_manifest, record_period
from airline_research.ingestion.common.periods import expand
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.on_time import MARKETING_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.models import run_all as run_module
from airline_research.models.flight_panel import build_flight_panel, diagnostics
from airline_research.util import paths
from airline_research.util.parquet_tables import read_table, write_table
from airline_research.util.paths import on_time_volume_dir

SHEETS = ["merge_coverage_by_carrier", "merge_coverage_by_quarter", "affected_event_summary"]
MONTHS = pd.period_range("2020-01", "2024-12", freq="M")

# AA leaves in January 2022 for good; HA leaves then too and returns in July 2023; DL stays.
SERVICE = {
    "AA": MONTHS[:24],
    "HA": [*MONTHS[:24], *MONTHS[42:]],
    "DL": MONTHS,
}
# The quarters each carrier flies in the flight sources. HA is in neither T-100 nor DB1B.
FLOWN = {
    "AA": ("2021Q4", "2022Q1"),
    "HA": ("2022Q1", "2023Q3"),
    "ZZ": ("2021Q1", "2025Q3"),
}
COLUMNS = [
    "carrier",
    "year_quarter",
    "year_quarter_exit",
    "year_quarter_return",
    "affected",
    "t100_matched",
    "db1b_matched",
    "carrier_type",
]
# In COLUMNS order. ZZ has no exit and no score.
EXPECTED = [
    ("AA", "2021Q4", "2022Q1", None, 0, 1, 1, "legacy"),
    ("AA", "2022Q1", "2022Q1", None, 1, 1, 1, "legacy"),
    ("HA", "2022Q1", "2022Q1", "2023Q3", 1, 0, 0, "unclassified"),
    ("HA", "2023Q3", "2022Q1", "2023Q3", 0, 0, 0, "unclassified"),
    ("ZZ", "2021Q1", None, None, 0, 1, 1, "unclassified"),
    ("ZZ", "2025Q3", None, None, 0, 1, 0, "unclassified"),
]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the build opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", refuse)


def publish(files, folder):
    """Upload every On-Time month in ``folder`` to the volume ``files``."""
    for period, record in read_manifest(folder).items():
        storage.upload_data_file(files, folder / record.file, record, on_time_volume_dir(period))


def write_periods(folder, schema, periods):
    folder.mkdir(parents=True)
    for period, rows in periods.items():
        table = pa.table(
            {f.name: pa.array([row.get(f.name) for row in rows], type=f.type) for f in schema},
            schema=schema,
        )
        staged = folder / f".{period}.stage"
        pq.write_table(table, staged)
        record_period(
            folder, period, staged, rows=len(rows), url="synthetic", downloaded_at="2024-01-01"
        )


def flying(year, quarter):
    return [carrier for carrier, flown in FLOWN.items() if f"{year}Q{quarter}" in flown]


def write_sources(raw):
    """Synthetic BOS-MIA sources over every period the merge reads."""
    on_time = {}
    for period in expand("month", "2021-01", "2025-12"):
        year, month = map(int, period.split("-"))
        on_time[period] = [
            {
                "Year": year,
                "Month": month,
                "Marketing_Airline_Network": carrier,
                "Operating_Airline": carrier,
                "Origin": "BOS",
                "Dest": "MIA",
                "Cancelled": 0.0,
            }
            # One month of each flown quarter is enough for a route-quarter.
            for carrier in (flying(year, (month + 2) // 3) if month % 3 == 1 else [])
        ]
    t100 = {
        str(year): [
            {
                "YEAR": year,
                "QUARTER": quarter,
                "UNIQUE_CARRIER": carrier,
                "ORIGIN": "BOS",
                "DEST": "MIA",
                "DEPARTURES_PERFORMED": 4.0,
                "DEPARTURES_SCHEDULED": 4.0,
                "SEATS": 40.0,
                "PASSENGERS": 32.0,
                "DISTANCE": 1258.0,
                "PAYLOAD": 100.0,
            }
            for quarter in range(1, 5)
            for carrier in flying(year, quarter)
            if carrier != "HA"
        ]
        for year in range(2021, 2026)
    }
    db1b = {
        period: [
            {
                "Year": int(period[:4]),
                "Quarter": int(period[-1]),
                "Origin": "BOS",
                "Dest": "MIA",
                "TkCarrier": carrier,
                "Passengers": 2.0,
                "MktFare": 100.0,
                "MktDistance": 1258.0,
                "MktCoupons": 1,
            }
            for carrier in flying(int(period[:4]), int(period[-1]))
            if carrier != "HA"
        ]
        for period in expand("quarter", "2021Q1", "2025Q2")
    }
    write_periods(raw / "on_time", MARKETING_SCHEMA, on_time)
    write_periods(raw / "t100", T100_SCHEMA, t100)
    write_periods(raw / "db1b", DB1B_SCHEMA, db1b)


def write_cleaned(cleaned, service):
    monthly = pd.DataFrame(
        [
            {
                "route": "BOS-MIA",
                "airport_1": "BOS",
                "airport_2": "MIA",
                "city_1": "BOS",
                "city_2": "MIA",
                "carrier": carrier,
                "carrier_name": f"{carrier} Airlines",
                "month": month,
                "active": True,
                "departures": 2,
                "seats": 200.0,
                "passengers": 160.0,
            }
            for carrier, months in service.items()
            for month in months
        ]
    )
    write_table(monthly, "route_exits", "marketing_monthly_routes", base_dir=cleaned)
    operators = monthly[["route", "carrier", "month"]].assign(
        operator=monthly["carrier"], performed_flights=2
    )
    write_table(operators, "route_exits", "marketing_operator_detail", base_dir=cleaned)


def write_scores(models):
    # HA is scored with no side and ZZ is absent, so the column holds both kinds of missing.
    scores = pd.DataFrame(
        {
            "carrier": ["AA", "HA"],
            "spectrum_score": [0.9, float("nan")],
            "spectrum_side": pd.Series(["closer_to_fsnc", None], dtype=object),
        }
    )
    write_table(scores, "business_model", "carrier_spectrum_scores", base_dir=models)


@pytest.fixture
def volume(monkeypatch):
    """The files of the workspace a new client signs in to."""
    files = FakeFiles()
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", lambda: MagicMock(files=files))
    return files


@pytest.fixture
def root(tmp_path, monkeypatch, volume):
    """A project root and volume holding the sources, cleaned tables and scores.

    On-Time is in the volume only; the copy it was published from is in ``local_on_time``.
    """
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)
    write_sources(tmp_path / "data" / "raw")
    publish(volume, tmp_path / "data" / "raw" / "on_time")
    shutil.move(tmp_path / "data" / "raw" / "on_time", tmp_path / "local_on_time")
    write_cleaned(tmp_path / "data" / "cleaned", SERVICE)
    write_scores(tmp_path / "data" / "models")
    return tmp_path


def read_panel(path):
    return read_table(path.parent.name, path.stem, base_dir=path.parent.parent)


def assert_panel(path):
    panel = read_panel(path).sort_values(["carrier", "year", "quarter"])
    assert list(panel[COLUMNS].itertuples(index=False, name=None)) == EXPECTED


def test_named_run_writes_the_panel_and_diagnostics_at_the_defaults(root, capsys):
    events = root / "data" / "models" / "route_exits"
    events.mkdir(parents=True)
    (events / "exit_events_marketing.parquet").write_bytes(b"stale")

    main(["model", "--only", "flight_panel"])

    panel_path = root / "data" / "models" / "flight_panel" / "flight_panel.parquet"
    assert_panel(panel_path)
    panel = read_panel(panel_path)
    assert list(panel.columns) == [
        *("route", "airport_1", "airport_2", "year", "quarter", "carrier"),
        *("scheduled_flights", "performed_flights", "cancellations"),
        *("departures", "scheduled_departures", "seats", "t100_passengers"),
        *("t100_direct_departures", "t100_crosswalk_departures", "t100_unmapped_departures"),
        *("t100_source_rows", "t100_distance"),
        *("payload", "t100_attribution_method", "t100_matched"),
        *("db1b_passengers", "db1b_distance", "avg_fare", "db1b_matched", "db1b_in_coverage"),
        *("year_quarter", "airline", "exit_start_month", "return_month"),
        *("year_quarter_exit", "year_quarter_return", "exit_status"),
        *("observed_absence_months", "active_months_in_prior_12", "departures_in_prior_12"),
        *("seats_in_prior_12", "passengers_in_prior_12", "competing_airline_count_at_exit"),
        *("competing_airlines_at_exit", "competing_departures_at_exit"),
        *("continued_by_other_airline_after_exit", "continuous_other_airline_service_months"),
        *("continuous_other_airline_service_through", "other_airline_continuation_status"),
        *("airlines_during_continuous_service", "affected", "spectrum_score", "spectrum_side"),
        *("carrier_type", "is_lcc", "is_hybrid", "is_legacy", "is_carrier_type_classified"),
    ]
    # The stale events file was replaced by a rerun of the exit model.
    assert len(read_table("route_exits", "exit_events_marketing", base_dir=events.parent)) == 2

    folder = root / "outputs" / "flight_panel"
    assert not (root / "output").exists()
    assert sorted(path.name for path in folder.iterdir()) == [
        "affected_observations.parquet",
        "coverage_diagnostics.xlsx",
        "diagnostics.json",
    ]
    assert list(pd.read_excel(folder / "coverage_diagnostics.xlsx", sheet_name=None)) == SHEETS
    affected = read_table("flight_panel", "affected_observations", base_dir=folder.parent)
    pd.testing.assert_frame_equal(
        affected, panel.loc[panel["affected"].eq(1)].reset_index(drop=True)
    )
    events_sheet = pd.read_excel(
        folder / "coverage_diagnostics.xlsx", sheet_name="affected_event_summary"
    )
    assert events_sheet["first_affected_quarter"].tolist() == ["2022Q1", "2022Q1"]
    summary = json.loads((folder / "diagnostics.json").read_text())
    assert (summary["rows"], summary["affected_rows"], summary["affected_events"]) == (6, 2, 2)
    assert "Exits come from data/cleaned/route_exits" in capsys.readouterr().err


def test_options_override_every_path(root, monkeypatch):
    moved = root / "moved"
    (root / "data" / "raw").rename(moved)
    (root / "local_on_time").rename(moved / "on_time")
    # A given raw folder needs no login.
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", lambda: pytest.fail("signed in"))
    scores = root / "data" / "models" / "business_model" / "carrier_spectrum_scores.parquet"
    scores.rename(root / "scores.parquet")

    main(
        [
            *("model", "--only", "flight_panel"),
            *("--raw-data-dir", str(moved)),
            *("--score-path", str(root / "scores.parquet")),
            *("--output-path", str(root / "out" / "panel.parquet")),
            *("--diagnostics-dir", str(root / "audit")),
        ]
    )

    assert_panel(root / "out" / "panel.parquet")
    assert (root / "audit" / "diagnostics.json").is_file()
    assert not (root / "outputs").exists()
    assert not (root / "data" / "models" / "flight_panel").exists()


def test_months_after_the_other_sources_end_stay_with_blank_fields(root, volume):
    later = root / "later"
    row = {
        "Year": 2026,
        "Month": 1,
        "Marketing_Airline_Network": "ZZ",
        "Operating_Airline": "ZZ",
        "Origin": "BOS",
        "Dest": "MIA",
        "Cancelled": 0.0,
    }
    write_periods(later, MARKETING_SCHEMA, {"2026-01": [row]})
    publish(volume, later)

    written = build_flight_panel()

    panel = read_panel(written["flight_panel"])
    (new,) = panel.loc[panel["year"].eq(2026)].to_dict("records")
    assert (new["t100_matched"], new["db1b_matched"], new["db1b_in_coverage"]) == (0, 0, 0)
    blanks = ["seats", "t100_passengers", "db1b_passengers", "avg_fare"]
    assert all(pd.isna(new[column]) for column in blanks)
    summary = json.loads(written["diagnostics"].read_text())
    assert summary["last_period"] == "2026Q1"


def test_run_all_reads_and_writes_under_the_folders_it_is_given(root):
    cleaned, models = root / "other_cleaned", root / "other_models"
    (root / "data" / "cleaned").rename(cleaned)
    (root / "data" / "models").rename(models)

    written = run_module.run_all("flight_panel", cleaned_base_dir=cleaned, base_dir=models)

    panel_path = written["flight_panel"]["flight_panel"]
    assert panel_path == models / "flight_panel" / "flight_panel.parquet"
    assert_panel(panel_path)
    assert (models / "route_exits" / "exit_events_marketing.parquet").is_file()
    assert not (root / "data" / "models").exists()


def test_no_affected_rows_still_writes_every_file(root):
    write_cleaned(root / "data" / "cleaned", {"DL": MONTHS})

    written = build_flight_panel()

    panel = read_panel(written["flight_panel"])
    assert panel["affected"].tolist() == [0] * len(EXPECTED)
    assert panel["year_quarter_exit"].isna().all()
    folder = root / "outputs" / "flight_panel"
    sheets = pd.read_excel(written["coverage_diagnostics"], sheet_name=None)
    assert list(sheets) == SHEETS
    assert sheets["affected_event_summary"].empty
    assert "affected_departures" in sheets["affected_event_summary"]
    affected = read_table("flight_panel", "affected_observations", base_dir=folder.parent)
    assert affected.empty
    assert list(affected.columns) == list(panel.columns)


def test_blank_exit_fields_are_written_as_null(root):
    # AA leaves for good. DL starts two years later, so no other airline served at the exit.
    write_cleaned(root / "data" / "cleaned", {"AA": MONTHS[:24], "DL": MONTHS[48:]})

    written = build_flight_panel()

    panel = read_panel(written["flight_panel"])
    folder = root / "outputs" / "flight_panel"
    affected = read_table("flight_panel", "affected_observations", base_dir=folder.parent)
    blanks = ["return_month", "continuous_other_airline_service_through"]
    for table in (panel.loc[panel["carrier"].eq("AA")], affected):
        assert not table.empty
        assert table[blanks].isna().all().all()


def test_a_run_of_every_model_leaves_the_panel_out(monkeypatch):
    ran = []
    for name in run_module._RUNS:
        monkeypatch.setitem(
            run_module._RUNS, name, lambda cleaned, base, name=name: ran.append(name) or {}
        )

    main(["model"])

    assert "flight_panel" not in ran
    assert ran == [name for name in run_module._RUNS if name not in run_module._NAMED_ONLY]


def test_help_says_raw_data_is_for_flights_and_where_exits_come_from(capsys):
    with pytest.raises(SystemExit):
        main(["model", "--only", "flight_panel", "--help"])

    text = " ".join(capsys.readouterr().out.split())
    assert "applies to flights only" in text
    assert "Exits come from data/cleaned/route_exits" in text


def test_an_output_that_is_not_parquet_is_refused_before_building(tmp_path):
    with pytest.raises(ValueError, match="Parquet"):
        build_flight_panel(output_path=tmp_path / "panel.xlsx")

    assert list(tmp_path.iterdir()) == []


def flight_rows():
    return pd.DataFrame(
        {
            "route": ["BOS-MIA", "BOS-MIA"],
            "airport_1": "BOS",
            "airport_2": "MIA",
            "carrier": "AA",
            "year": 2025,
            "quarter": 1,
            "year_quarter": "2025Q1",
            "affected": 1,
            "t100_matched": 1,
            "db1b_in_coverage": 1,
            "db1b_matched": 1,
            "departures": 10,
            "db1b_passengers": 100,
            "is_carrier_type_classified": 1,
            "t100_attribution_method": "direct",
        }
    )


def test_a_table_too_long_for_a_sheet_writes_nothing(tmp_path, monkeypatch):
    # One carrier row below a header needs two sheet rows.
    monkeypatch.setattr(diagnostics, "EXCEL_MAX_ROWS", 1)

    with pytest.raises(ValueError, match="merge_coverage_by_carrier has 1 rows"):
        diagnostics.write_diagnostics(flight_rows(), tmp_path)

    assert list(tmp_path.iterdir()) == []


def test_duplicate_merge_keys_fail_after_the_diagnostics_are_written(tmp_path):
    with pytest.raises(ValueError, match="1 duplicate merge keys"):
        diagnostics.write_diagnostics(flight_rows(), tmp_path)

    assert json.loads((tmp_path / "diagnostics.json").read_text())["duplicate_merge_keys"] == 1
