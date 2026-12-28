"""The route_exits run function writes the three prep tables the command would compute."""

import socket
from unittest.mock import MagicMock

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_volume_storage import FakeFiles

from airline_research import storage
from airline_research.cleaning import output
from airline_research.cleaning.on_time import source as on_time_source
from airline_research.cleaning.output import read_table
from airline_research.cleaning.route_exits import run as run_module
from airline_research.cleaning.route_exits import run_route_exits
from airline_research.ingestion.common.manifest import read_manifest, record_period
from airline_research.ingestion.on_time import MARKETING_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.route_exits import data as route_data
from airline_research.route_exits.domain import MonthlyExitOptions
from airline_research.util.paths import on_time_volume_dir

TABLES = ("operator_monthly_routes", "marketing_monthly_routes", "marketing_operator_detail")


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


def segment(year, origin, destination, departures=5.0, service_class="F"):
    return {
        "YEAR": year,
        "MONTH": 1,
        "CLASS": service_class,
        "ORIGIN": origin,
        "DEST": destination,
        "UNIQUE_CARRIER": "AA",
        "DEPARTURES_PERFORMED": departures,
        "SEATS": 100.0,
        "PASSENGERS": 80.0,
    }


def flight(month, origin, destination, marketing="AA", cancelled=0.0):
    return {
        "Year": 2021,
        "Month": month,
        "Origin": origin,
        "Dest": destination,
        "Marketing_Airline_Network": marketing,
        "Operating_Airline": "MQ",
        "Cancelled": cancelled,
    }


def write_t100(folder):
    # A reverse direction, a route below the activity threshold and a non-F class, so each
    # default changes the result.
    return write_periods(
        folder,
        T100_SCHEMA,
        {
            "2020": [segment(2020, "ORD", "ATL")],
            "2021": [
                segment(2021, "ORD", "ATL"),
                segment(2021, "ATL", "ORD"),
                segment(2021, "DFW", "AUS", departures=0.0),
                segment(2021, "BOS", "JFK", service_class="G"),
            ],
        },
    )


def write_on_time(folder):
    return write_periods(
        folder,
        MARKETING_SCHEMA,
        {
            "2021-01": [flight(1, "ORD", "ATL"), flight(1, "ATL", "ORD")],
            "2021-02": [flight(2, "DFW", "AUS", cancelled=1.0), flight(2, "BOS", "JFK", "ZZ")],
        },
    )


def use_volume(monkeypatch, source):
    """Publish the months of ``source`` to a fake volume behind the Databricks client."""
    # The few months published here stand for a finished volume.
    monkeypatch.setattr(on_time_source, "REQUIRED_THROUGH", "2021-01")
    files = FakeFiles()
    for period, record in read_manifest(source).items():
        storage.upload_data_file(files, source / record.file, record, on_time_volume_dir(period))
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", lambda: MagicMock(files=files))


def command_frames(t100, on_time):
    """The preparation of the raw-data route-exit analysis with its default options."""
    options = MonthlyExitOptions(t100=(t100,), marketing_data=on_time)
    operator_monthly, _ = route_data.load_monthly_routes_with_options(options)
    monthly, detail, _ = route_data.load_marketing_monthly_routes_with_options(options)
    return dict(zip(TABLES, (operator_monthly, monthly, detail), strict=True))


def assert_tables_match(base_dir, expected):
    for table in TABLES:
        pd.testing.assert_frame_equal(
            read_table("route_exits", table, base_dir=base_dir), expected[table], check_exact=True
        )


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the run function opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def test_no_arguments_writes_the_default_tables(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    cleaned = tmp_path / "cleaned"
    t100 = write_t100(raw / "t100")
    on_time = write_on_time(tmp_path / "published")
    use_volume(monkeypatch, on_time)
    monkeypatch.setattr(run_module, "raw_dir", lambda: raw)
    monkeypatch.setattr(output, "cleaned_dir", lambda: cleaned)

    paths = run_route_exits()

    assert paths == {table: cleaned / "route_exits" / f"{table}.parquet" for table in TABLES}
    assert_tables_match(cleaned, command_frames(t100, on_time))


def test_given_folders_and_base_dir_are_used(tmp_path):
    t100 = write_t100(tmp_path / "segments")
    on_time = write_on_time(tmp_path / "flights")

    run_route_exits(t100_folders=(t100,), marketing_folder=on_time, base_dir=tmp_path / "out")

    assert_tables_match(tmp_path / "out", command_frames(t100, on_time))


@pytest.mark.parametrize(
    ("missing", "message"),
    [("t100", "No T-100 years"), ("on_time", "No on-time months")],
)
def test_a_missing_input_raises_and_writes_no_table(tmp_path, missing, message):
    t100 = tmp_path / "t100"
    on_time = tmp_path / "on_time"
    if missing != "t100":
        write_t100(t100)
    if missing != "on_time":
        write_on_time(on_time)

    with pytest.raises(FileNotFoundError, match=message):
        run_route_exits(t100_folders=(t100,), marketing_folder=on_time, base_dir=tmp_path / "out")

    assert not (tmp_path / "out").exists()


def test_an_incomplete_volume_leaves_earlier_files_as_they_were(tmp_path, monkeypatch):
    t100 = write_t100(tmp_path / "t100")
    on_time = write_on_time(tmp_path / "on_time")
    out = tmp_path / "out"
    paths = run_route_exits(t100_folders=(t100,), marketing_folder=on_time, base_dir=out)
    before = {table: path.read_bytes() for table, path in paths.items()}
    gap = write_periods(tmp_path / "gap", MARKETING_SCHEMA, {"2021-02": [flight(2, "ORD", "ATL")]})
    use_volume(monkeypatch, gap)

    with pytest.raises(ValueError, match="lacks On-Time months 2021-01"):
        run_route_exits(t100_folders=(t100,), base_dir=out)

    assert {table: path.read_bytes() for table, path in paths.items()} == before
