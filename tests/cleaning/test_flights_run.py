"""The flights run function writes the route-quarter table flight_pipeline returns."""

import logging
import socket
from unittest.mock import MagicMock

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_volume_storage import FakeFiles

from airline_research import storage
from airline_research.cleaning import output
from airline_research.cleaning.flights import flight_pipeline, run_flights
from airline_research.cleaning.flights import run as run_module
from airline_research.cleaning.output import read_table
from airline_research.ingestion.common.manifest import read_manifest, record_period
from airline_research.ingestion.common.periods import expand
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.on_time import MARKETING_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.util.paths import on_time_volume_dir

TABLE = "route_quarters"


def write_periods(folder, schema, periods):
    folder.mkdir(parents=True, exist_ok=True)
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


def flight(period, carrier):
    year, month = map(int, period.split("-"))
    return {
        "Year": year,
        "Month": month,
        "Marketing_Airline_Network": carrier,
        "Operating_Airline": carrier,
        "Origin": "BOS",
        "Dest": "MIA",
        "Cancelled": 0.0,
    }


def segment(year, carrier, departures):
    return {
        "YEAR": year,
        "QUARTER": 1,
        "UNIQUE_CARRIER": carrier,
        "ORIGIN": "BOS",
        "DEST": "MIA",
        "DEPARTURES_PERFORMED": departures,
        "DEPARTURES_SCHEDULED": departures,
        "SEATS": departures * 10,
        "PASSENGERS": departures * 8,
        "DISTANCE": 1258.0,
        "PAYLOAD": 100.0,
    }


def fare(period, carrier, passengers):
    return {
        "Year": int(period[:4]),
        "Quarter": int(period[-1]),
        "Origin": "BOS",
        "Dest": "MIA",
        "TkCarrier": carrier,
        "Passengers": passengers,
        "MktFare": 100.0,
        "MktDistance": 1258.0,
        "MktCoupons": 1,
    }


def write_sources(raw):
    """Every period the merge reads; in 2021Q1, HA has no departures and no passengers."""
    write_periods(
        raw / "on_time",
        MARKETING_SCHEMA,
        {
            period: [flight(period, "ZZ")] + ([flight(period, "HA")] if period == "2021-01" else [])
            for period in expand("month", "2021-01", "2025-12")
        },
    )
    write_periods(
        raw / "t100",
        T100_SCHEMA,
        {
            str(year): [segment(year, "ZZ", 4.0)]
            + ([segment(year, "HA", 0.0)] if year == 2021 else [])
            for year in range(2021, 2026)
        },
    )
    write_periods(
        raw / "db1b",
        DB1B_SCHEMA,
        {
            period: [fare(period, "ZZ", 2.0)]
            + ([fare(period, "HA", 0.0)] if period == "2021Q1" else [])
            for period in expand("quarter", "2021Q1", "2025Q2")
        },
    )


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the run function opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def publish(folder):
    """A fake volume holding every month recorded in ``folder``."""
    files = FakeFiles()
    for period, record in read_manifest(folder).items():
        storage.upload_data_file(files, folder / record.file, record, on_time_volume_dir(period))
    return files


def write_on_time_months(folder, carrier, first, last):
    write_periods(
        folder,
        MARKETING_SCHEMA,
        {period: [flight(period, carrier)] for period in expand("month", first, last)},
    )


def test_no_arguments_writes_the_merged_route_quarters_from_the_volume(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    write_sources(raw)
    client = MagicMock(files=publish((raw / "on_time").rename(tmp_path / "published")))
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", lambda: client)
    cleaned = tmp_path / "cleaned"
    monkeypatch.setattr(run_module, "raw_dir", lambda: raw)
    monkeypatch.setattr(output, "cleaned_dir", lambda: cleaned)

    paths = run_flights()

    assert paths == {TABLE: cleaned / "flights" / f"{TABLE}.parquet"}
    written = read_table("flights", TABLE, base_dir=cleaned)
    expected = flight_pipeline(raw, on_time_dir=tmp_path / "published")
    pd.testing.assert_frame_equal(written, expected, check_exact=True)
    assert len(written) == 21
    # assert_frame_equal does not tell pd.NA from NaN, so look at the values themselves.
    ha = written.set_index(["carrier", "year", "quarter"]).loc[("HA", 2021, 1)]
    assert all(ha[column] is pd.NA for column in ("t100_distance", "payload", "avg_fare"))
    unmatched = written.query("year == 2025 and quarter == 4").iloc[0]
    assert all(pd.isna(unmatched[c]) and unmatched[c] is not pd.NA for c in ("payload", "avg_fare"))


@pytest.mark.parametrize(
    ("source", "period"), [("on_time", "2025-12"), ("t100", "2025"), ("db1b", "2025Q2")]
)
def test_missing_input_raises_the_merge_error_and_writes_no_table(tmp_path, source, period):
    raw = tmp_path / "raw"
    write_sources(raw)
    (missing,) = (raw / source).glob(f"*{period}*.parquet")
    missing.unlink()
    with pytest.raises(Exception) as merge_error:
        flight_pipeline(raw)

    with pytest.raises(merge_error.type) as run_error:
        run_flights(raw_folder=raw, base_dir=tmp_path / "out")

    assert str(run_error.value) == str(merge_error.value)
    assert not (tmp_path / "out").exists()


def test_months_after_2025_are_kept_blank_and_leave_earlier_rows_as_they_were(tmp_path):
    raw = tmp_path / "raw"
    write_sources(raw)
    before = flight_pipeline(raw)
    write_on_time_months(raw / "on_time", "ZZ", "2026-01", "2026-04")

    run_flights(raw_folder=raw, base_dir=tmp_path / "out")

    written = read_table("flights", TABLE, base_dir=tmp_path / "out")
    later = written[written["year"] == 2026]
    assert later[["quarter", "scheduled_flights"]].values.tolist() == [[1, 3], [2, 1]]
    flags = ["t100_matched", "db1b_matched", "db1b_in_coverage"]
    assert (later[flags] == 0).all().all()
    sources = written.columns[written.columns.get_loc("cancellations") + 1 :].drop(flags)
    assert later[sources].isna().all().all()
    earlier = written[written["year"] < 2026]
    output.write_table(before, "flights", "before", base_dir=tmp_path / "out")
    stored = read_table("flights", "before", base_dir=tmp_path / "out")
    pd.testing.assert_frame_equal(earlier, stored, check_exact=True)


@pytest.mark.parametrize("with_raw_folder", [True, False], ids=["over-raw-folder", "alone"])
def test_on_time_dir_is_the_only_on_time_read_and_needs_no_login(
    tmp_path, monkeypatch, with_raw_folder
):
    # The autouse guard in conftest fails the test if a WorkspaceClient is created.
    raw = tmp_path / "raw"
    write_sources(raw)
    given = tmp_path / "given"
    write_on_time_months(given, "QQ", "2021-01", "2021-03")
    monkeypatch.setattr(run_module, "raw_dir", lambda: raw)

    run_flights(
        raw_folder=raw if with_raw_folder else None,
        on_time_dir=given,
        base_dir=tmp_path / "out",
    )

    written = read_table("flights", TABLE, base_dir=tmp_path / "out")
    assert written[["carrier", "year", "quarter"]].values.tolist() == [["QQ", 2021, 1]]


def test_a_gap_before_the_newest_month_raises_and_writes_no_table(tmp_path):
    raw = tmp_path / "raw"
    write_sources(raw)
    write_on_time_months(raw / "on_time", "ZZ", "2026-02", "2026-02")

    with pytest.raises(ValueError, match="2026-01"):
        run_flights(raw_folder=raw, base_dir=tmp_path / "out")

    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("newest", "partial"),
    [("2025-12", False), ("2026-02", True), ("2026-03", False), ("2026-04", True)],
)
def test_a_run_logs_the_months_read_and_warns_of_a_partial_last_quarter(
    tmp_path, caplog, newest, partial
):
    raw = tmp_path / "raw"
    write_sources(raw)
    if newest > "2025-12":
        write_on_time_months(raw / "on_time", "ZZ", "2026-01", newest)
    caplog.set_level(logging.INFO, logger="airline_research.cleaning.flights.on_time")

    run_flights(raw_folder=raw, base_dir=tmp_path / "out")

    assert f"On-Time months 2021-01 to {newest}" in caplog.text
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert [("partial" in m and newest in m) for m in warnings] == ([True] if partial else [])
    written = read_table("flights", TABLE, base_dir=tmp_path / "out")
    quarters = zip(written["year"], written["quarter"], strict=True)
    assert max(quarters) == (int(newest[:4]), (int(newest[-2:]) + 2) // 3)
