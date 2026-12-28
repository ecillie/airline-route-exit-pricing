"""The flights run function writes the route-quarter table flight_pipeline returns."""

import socket

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning import output
from airline_research.cleaning.flights import flight_pipeline, run_flights
from airline_research.cleaning.flights import run as run_module
from airline_research.cleaning.output import read_table
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.common.periods import expand
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.on_time import MARKETING_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA

TABLE = "route_quarters"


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


def test_no_arguments_writes_the_merged_route_quarters(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    write_sources(raw)
    cleaned = tmp_path / "cleaned"
    monkeypatch.setattr(run_module, "raw_dir", lambda: raw)
    monkeypatch.setattr(output, "cleaned_dir", lambda: cleaned)

    paths = run_flights()

    assert paths == {TABLE: cleaned / "flights" / f"{TABLE}.parquet"}
    written = read_table("flights", TABLE, base_dir=cleaned)
    pd.testing.assert_frame_equal(written, flight_pipeline(raw), check_exact=True)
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
