"""The ulcc run function writes the two aggregate tables the command would compute."""

import socket

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning import output
from airline_research.cleaning.output import read_table
from airline_research.cleaning.ulcc import run as run_module
from airline_research.cleaning.ulcc import run_ulcc
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.ulcc import data as ulcc_data
from airline_research.ulcc.cli import parse_args
from airline_research.ulcc.domain import quarterly_options_from_namespace

TABLES = ("t100_carrier_market_quarters", "db1b_market_quarters")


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
    return folder


def segment(year):
    return {
        "YEAR": year,
        "QUARTER": 1,
        "ORIGIN": "ORD",
        "DEST": "ATL",
        "UNIQUE_CARRIER": "NK",
        "DEPARTURES_PERFORMED": 5.0,
        "SEATS": 100.0,
        "PASSENGERS": 80.0,
        "DISTANCE": 600.0,
    }


def fare(year, mkt_fare):
    return {
        "Year": year,
        "Quarter": 1,
        "Origin": "ORD",
        "Dest": "ATL",
        "MktFare": mkt_fare,
        "Passengers": 1.0,
        "MktMilesFlown": 600.0,
    }


def write_t100(folder, schema=T100_SCHEMA):
    return write_periods(folder, schema, {"2019": [segment(2019)], "2024": [segment(2024)]})


def write_db1b(folder, schema=DB1B_SCHEMA):
    # Fares on and just outside both default bounds, so another bound changes the result.
    fares = (19.99, 20.0, 100.0, 5000.0, 5000.01)
    return write_periods(
        folder,
        schema,
        {"2019Q1": [fare(2019, value) for value in fares], "2024Q1": [fare(2024, 150.0)]},
    )


def command_frames(t100, db1b):
    """The preparation as the ulcc command runs it with no options."""
    options = quarterly_options_from_namespace(parse_args([]))
    carrier_market, _ = ulcc_data.load_t100_aggregated(
        [str(t100)], options.start_quarter, options.end_quarter
    )
    fares, _ = ulcc_data.load_db1b_aggregated(
        [str(db1b)],
        options.start_quarter,
        options.end_quarter,
        options.fare_min,
        options.fare_max,
    )
    return dict(zip(TABLES, (carrier_market, fares), strict=True))


def assert_tables_match(base_dir, expected):
    for table in TABLES:
        pd.testing.assert_frame_equal(
            read_table("ulcc", table, base_dir=base_dir), expected[table], check_exact=True
        )


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the run function opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def test_no_arguments_writes_the_command_default_tables(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    cleaned = tmp_path / "cleaned"
    t100 = write_t100(raw / "t100")
    db1b = write_db1b(raw / "db1b")
    monkeypatch.setattr(run_module, "raw_dir", lambda: raw)
    monkeypatch.setattr(output, "cleaned_dir", lambda: cleaned)

    paths = run_ulcc()

    assert paths == {table: cleaned / "ulcc" / f"{table}.parquet" for table in TABLES}
    assert_tables_match(cleaned, command_frames(t100, db1b))


def test_given_folders_and_base_dir_are_used(tmp_path):
    t100 = write_t100(tmp_path / "segments")
    db1b = write_db1b(tmp_path / "tickets")

    run_ulcc(t100_folders=(t100,), db1b_folders=(db1b,), base_dir=tmp_path / "out")

    assert_tables_match(tmp_path / "out", command_frames(t100, db1b))


@pytest.mark.parametrize(
    ("missing", "message"),
    [("t100", "No t100 years"), ("db1b", "No db1b quarters")],
)
def test_a_missing_input_raises_and_writes_no_table(tmp_path, missing, message):
    t100 = tmp_path / "t100"
    db1b = tmp_path / "db1b"
    if missing != "t100":
        write_t100(t100)
    if missing != "db1b":
        write_db1b(db1b)

    with pytest.raises(FileNotFoundError, match=message):
        run_ulcc(t100_folders=(t100,), db1b_folders=(db1b,), base_dir=tmp_path / "out")

    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("column", ["DISTANCE", "MktFare"])
def test_a_file_without_a_needed_column_raises_naming_it(tmp_path, column):
    def without(schema):
        return pa.schema([field for field in schema if field.name != column])

    t100 = write_t100(tmp_path / "t100", without(T100_SCHEMA))
    db1b = write_db1b(tmp_path / "db1b", without(DB1B_SCHEMA))

    with pytest.raises(pa.ArrowInvalid, match=column):
        run_ulcc(t100_folders=(t100,), db1b_folders=(db1b,), base_dir=tmp_path / "out")

    assert not (tmp_path / "out").exists()
