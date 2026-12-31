import json
import tempfile
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import requests
from test_airports_command import airport_volume, use_volume

from airline_research.airports import source_service
from airline_research.airports.domain import AirportLocationOptions
from airline_research.airports.source_service import AirportSource
from airline_research.airports.use_cases import AirportDependencies, run_airport_location_analysis
from airline_research.cli import main
from airline_research.ingestion.airports import read_master
from airline_research.ingestion.airports.schema import MASTER_SCHEMA
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.db1b.schema import DB1B_SCHEMA
from airline_research.ingestion.t100.schema import T100_SCHEMA
from airline_research.util import paths
from airline_research.util.paths import VOLUME_ROOT, volume_dir

DOWNLOADED_AT = "2026-03-04T05:06:07+00:00"

INT64_COLUMNS = [
    "AIRPORT_SEQ_ID",
    "AIRPORT_ID",
    "AIRPORT_WAC",
    "AIRPORT_STATE_FIPS",
    "CITY_MARKET_ID",
    "AIRPORT_IS_CLOSED",
    "AIRPORT_IS_LATEST",
]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(requests.Session, "request", refuse)


def arrow_table(schema: pa.Schema, rows: list[dict]) -> pa.Table:
    return pa.table(
        {
            field.name: pa.array([row.get(field.name) for row in rows], type=field.type)
            for field in schema
        },
        schema=schema,
    )


def write_table(folder: Path, period: str, schema: pa.Schema, rows: list[dict]) -> None:
    table = arrow_table(schema, rows)
    staged = folder.parent / f"staged-{folder.name}-{period}.parquet"
    pq.write_table(table, staged)
    record_period(
        folder, period, staged, rows=len(rows), url="synthetic", downloaded_at=DOWNLOADED_AT
    )


MASTER_ROWS = [
    {
        "AIRPORT_SEQ_ID": 1129806,
        "AIRPORT_ID": 11298,
        "AIRPORT": " dfw ",
        "DISPLAY_AIRPORT_NAME": "Dallas/Fort Worth International",
        "DISPLAY_AIRPORT_CITY_NAME_FULL": "Dallas/Fort Worth, TX",
        "AIRPORT_WAC": 74,
        "AIRPORT_COUNTRY_NAME": "United States",
        "AIRPORT_COUNTRY_CODE_ISO": " us ",
        "AIRPORT_STATE_NAME": "Texas",
        "AIRPORT_STATE_CODE": "tx",
        "AIRPORT_STATE_FIPS": "48",
        "CITY_MARKET_ID": 30194,
        "DISPLAY_CITY_MARKET_NAME_FULL": "Dallas/Fort Worth, TX",
        "LATITUDE": 32.89,
        "LONGITUDE": -97.04,
        "UTC_LOCAL_TIME_VARIATION": "-0600",
        "AIRPORT_START_DATE": "7/1/1984 12:00:00 AM",
        "AIRPORT_THRU_DATE": "",
        "AIRPORT_IS_CLOSED": 0,
        "AIRPORT_IS_LATEST": 1,
    },
    {
        "AIRPORT_SEQ_ID": 1289206,
        "AIRPORT_ID": 12892,
        "AIRPORT": "",
        "DISPLAY_AIRPORT_NAME": "",
        "DISPLAY_AIRPORT_CITY_NAME_FULL": "Los Angeles, CA",
        "AIRPORT_WAC": None,
        "AIRPORT_COUNTRY_NAME": "United States",
        "AIRPORT_COUNTRY_CODE_ISO": "",
        "AIRPORT_STATE_NAME": "",
        "AIRPORT_STATE_CODE": "",
        "AIRPORT_STATE_FIPS": "",
        "CITY_MARKET_ID": None,
        "DISPLAY_CITY_MARKET_NAME_FULL": "",
        "LATITUDE": None,
        "LONGITUDE": None,
        "UTC_LOCAL_TIME_VARIATION": "",
        "AIRPORT_START_DATE": "",
        "AIRPORT_THRU_DATE": "",
        "AIRPORT_IS_CLOSED": 1,
        "AIRPORT_IS_LATEST": None,
    },
]


@pytest.fixture
def master_folder(tmp_path):
    folder = tmp_path / "airports"
    write_table(folder, "master", MASTER_SCHEMA, MASTER_ROWS)
    return folder


def test_load_master_gives_the_dtypes_and_values_of_the_old_loader(master_folder):
    master = source_service.load_master_coordinate(master_folder)

    assert list(master.columns) == list(MASTER_SCHEMA.names)
    for column in INT64_COLUMNS:
        assert str(master[column].dtype) == "Int64", column
    assert master["LATITUDE"].dtype == "float64"
    assert master["LONGITUDE"].dtype == "float64"
    assert master["AIRPORT_STATE_FIPS"].tolist() == [48, pd.NA]
    assert master["AIRPORT_WAC"].tolist() == [74, pd.NA]
    assert master["AIRPORT_IS_LATEST"].tolist() == [1, pd.NA]
    assert master["AIRPORT"].tolist() == ["DFW", pd.NA]
    assert master["AIRPORT_COUNTRY_CODE_ISO"].tolist() == ["US", pd.NA]
    assert master["AIRPORT_STATE_CODE"].tolist() == ["TX", pd.NA]
    assert master["LATITUDE"].iloc[0] == 32.89
    assert pd.isna(master["LATITUDE"].iloc[1])


def test_load_master_turns_empty_text_in_every_text_column_into_missing(master_folder):
    master = source_service.load_master_coordinate(master_folder)

    blank = master.iloc[1]
    for column in (
        "DISPLAY_AIRPORT_NAME",
        "AIRPORT_STATE_NAME",
        "DISPLAY_CITY_MARKET_NAME_FULL",
        "UTC_LOCAL_TIME_VARIATION",
        "AIRPORT_START_DATE",
        "AIRPORT_THRU_DATE",
    ):
        assert pd.isna(blank[column]), column
    assert master["UTC_LOCAL_TIME_VARIATION"].iloc[0] == "-0600"
    assert not (master.select_dtypes(exclude="number").eq("").any().any())


def test_load_master_does_not_modify_the_recorded_file(master_folder):
    source_service.load_master_coordinate(master_folder)

    assert read_master(master_folder)["AIRPORT"].tolist() == [" dfw ", ""]


def test_load_master_without_a_recorded_file_names_the_download_command(tmp_path):
    with pytest.raises(
        ValueError, match=r"not in the manifest.*uv run airline-research ingest --only airports"
    ):
        source_service.load_master_coordinate(tmp_path)


def test_retrieved_at_is_the_manifest_download_time(master_folder):
    assert source_service.master_retrieved_at(master_folder) == DOWNLOADED_AT


def test_retrieved_at_without_a_recorded_master_raises(tmp_path):
    with pytest.raises(ValueError, match=f"not in the manifest of {tmp_path}"):
        source_service.master_retrieved_at(tmp_path)


def test_use_case_reads_the_three_folders_of_the_fetched_folder(tmp_path):
    sources = [AirportSource("t100", tmp_path / "t100", ("2021",))]
    master = pd.DataFrame({"AIRPORT_ID": [1]})
    observed = pd.DataFrame({"x": [1]})
    events = []

    def build_dimension(seen_observed, seen_master, *, retrieved_at):
        events.append(("build", retrieved_at))
        assert seen_observed is observed
        assert seen_master is master
        return pd.DataFrame({"airport_key": ["id:1"]})

    dependencies = AirportDependencies(
        discover=lambda inputs: events.append(("discover", tuple(inputs))) or sources,
        collect=lambda found, *, chunksize: (observed, 7),
        load_master=lambda path: events.append(("load", path)) or master,
        retrieved_at=lambda path: events.append(("stamp", path)) or "STAMP",
        build_dimension=build_dimension,
        report_discovery=lambda count: events.append(("discovery", count)),
    )

    airports, periods, rows = run_airport_location_analysis(
        AirportLocationOptions(), tmp_path, dependencies
    )

    assert list(airports["airport_key"]) == ["id:1"]
    assert (periods, rows) == (1, 7)
    assert events == [
        ("discover", (tmp_path / "t100", tmp_path / "db1b")),
        ("discovery", 1),
        ("load", tmp_path / "airports"),
        ("stamp", tmp_path / "airports"),
        ("build", "STAMP"),
    ]


T100_ROWS = [
    {
        "YEAR": 2021,
        "ORIGIN": "DFW",
        "ORIGIN_AIRPORT_ID": 11298,
        "ORIGIN_AIRPORT_SEQ_ID": 1129806,
        "ORIGIN_CITY_MARKET_ID": 30194,
        "ORIGIN_CITY_NAME": "Dallas/Fort Worth, TX",
        "ORIGIN_STATE_ABR": "TX",
        "DEST": "LAX",
        "DEST_AIRPORT_ID": 12892,
        "DEST_AIRPORT_SEQ_ID": 1289206,
        "DEST_CITY_MARKET_ID": 32575,
        "DEST_CITY_NAME": "Los Angeles, CA",
        "DEST_STATE_ABR": "CA",
    }
]

DB1B_ROWS = [
    {
        "Year": 2022,
        "Origin": "DFW",
        "OriginAirportID": 11298,
        "OriginAirportSeqID": 1129806,
        "OriginCityMarketID": 30194,
        "OriginState": "TX",
        "OriginCountry": "United States",
        "Dest": "LAX",
        "DestAirportID": 12892,
        "DestAirportSeqID": 1289206,
        "DestCityMarketID": 32575,
        "DestState": "CA",
        "DestCountry": "United States",
    }
]


@pytest.fixture
def temporary_root(tmp_path, monkeypatch):
    """Where the command's temporary folders are made, so that what it leaves can be seen."""
    folder = tmp_path / "temporary"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


def synthetic_volume(tmp_path, monkeypatch, *, t100: pa.Table | None = None):
    files = airport_volume(
        tmp_path,
        {
            "t100": arrow_table(T100_SCHEMA, T100_ROWS) if t100 is None else t100,
            "db1b": arrow_table(DB1B_SCHEMA, DB1B_ROWS),
            "airports": arrow_table(MASTER_SCHEMA, MASTER_ROWS),
        },
        downloaded_at=DOWNLOADED_AT,
    )
    use_volume(monkeypatch, files)
    return files


def report_command(tmp_path, *options: str) -> tuple[Path, Path, list[str]]:
    output = tmp_path / "out" / "airports.xlsx"
    diagnostics_path = tmp_path / "out" / "diagnostics.json"
    command = ["visualize", "--only", "airports", "--output", str(output)]
    return output, diagnostics_path, [*command, "--diagnostics", str(diagnostics_path), *options]


def test_the_command_builds_the_report_from_the_volume(
    tmp_path, monkeypatch, temporary_root, capsys
):
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path / "project")
    synthetic_volume(tmp_path, monkeypatch)
    output, diagnostics_path, command = report_command(tmp_path)

    main(command)

    airports = pd.read_excel(output)
    assert sorted(airports["bts_airport_id"]) == [11298, 12892]
    dfw = airports[airports["bts_airport_id"].eq(11298)].iloc[0]
    assert dfw["airport_code"] == "DFW"
    assert dfw["country_iso"] == "US"
    assert dfw["state_code"] == "TX"
    assert dfw["location_status"] == "matched"
    assert dfw["source_retrieved_at_utc"] == DOWNLOADED_AT
    assert dfw["source_files"].startswith(VOLUME_ROOT)
    assert f"{volume_dir('t100', '2021')}/data.parquet" in dfw["source_files"]
    assert f"{volume_dir('db1b', '2025Q2')}/data.parquet" in dfw["source_files"]
    assert str(temporary_root) not in dfw["source_files"]
    lax = airports[airports["bts_airport_id"].eq(12892)].iloc[0]
    assert lax["location_status"] == "matched_missing_coordinates"
    diagnostics = json.loads(diagnostics_path.read_text(encoding="utf-8"))
    assert diagnostics["master_coordinate_folder"] == volume_dir("airports", "master")
    assert "master_coordinate_cache" not in diagnostics
    assert diagnostics["airport_rows"] == 2
    assert diagnostics["input_files"] == 23
    assert f"Wrote {output.resolve()}" in capsys.readouterr().err
    assert list(temporary_root.iterdir()) == []


def test_no_fetched_file_is_left_when_reading_fails(tmp_path, monkeypatch, temporary_root):
    files = synthetic_volume(tmp_path, monkeypatch, t100=pa.table({"unexpected": [1]}))
    output, diagnostics_path, command = report_command(tmp_path)

    with pytest.raises(SystemExit):
        main(command)

    assert files.data_downloads
    assert list(temporary_root.iterdir()) == []
    assert not output.exists()
    assert not diagnostics_path.exists()


def test_no_fetched_file_is_left_when_strict_fails(tmp_path, monkeypatch, temporary_root):
    files = synthetic_volume(tmp_path, monkeypatch)
    output, diagnostics_path, command = report_command(tmp_path, "--strict")

    with pytest.raises(SystemExit) as stopped:
        main(command)

    assert "lacks a validated location" in stopped.value.code
    assert files.data_downloads
    assert output.exists()
    assert diagnostics_path.exists()
    assert list(temporary_root.iterdir()) == []
