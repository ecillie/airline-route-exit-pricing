import importlib.util
import json
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.airports import cli, source_service
from airline_research.airports.domain import AirportLocationOptions
from airline_research.airports.source_service import AirportSource
from airline_research.airports.use_cases import AirportDependencies, run_airport_location_analysis
from airline_research.ingestion.airports import read_master
from airline_research.ingestion.airports.schema import MASTER_SCHEMA
from airline_research.ingestion.common.manifest import read_manifest, record_period
from airline_research.ingestion.db1b.schema import DB1B_SCHEMA
from airline_research.ingestion.t100.schema import T100_SCHEMA

REPO_ROOT = Path(__file__).resolve().parents[2]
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


def write_table(folder: Path, period: str, schema: pa.Schema, rows: list[dict]) -> None:
    table = pa.table(
        {
            field.name: pa.array([row.get(field.name) for row in rows], type=field.type)
            for field in schema
        },
        schema=schema,
    )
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
    with pytest.raises(ValueError, match=r"not in the manifest.*download_master\(refresh=True\)"):
        source_service.load_master_coordinate(tmp_path)


@pytest.mark.parametrize(
    ("fetched", "action"),
    [(["master"], "downloaded"), ([], "reused")],
)
@pytest.mark.parametrize("refresh", [False, True])
def test_download_action_follows_what_download_master_fetched(
    monkeypatch, tmp_path, fetched, action, refresh
):
    calls = []

    def fake_download_master(folder, *, refresh=False):
        calls.append((folder, refresh))
        return fetched

    monkeypatch.setattr(source_service, "download_master", fake_download_master)

    assert source_service.download_master_coordinate(tmp_path, refresh=refresh) == action
    assert calls == [(tmp_path, refresh)]


def test_download_reuses_a_recorded_master_without_touching_it(master_folder):
    before = (master_folder / read_manifest(master_folder)["master"].file).read_bytes()

    assert source_service.download_master_coordinate(master_folder) == "reused"

    assert (master_folder / read_manifest(master_folder)["master"].file).read_bytes() == before


def test_retrieved_at_is_the_manifest_download_time(master_folder):
    assert source_service.master_retrieved_at(master_folder) == DOWNLOADED_AT


def test_retrieved_at_without_a_recorded_master_raises(tmp_path):
    with pytest.raises(ValueError, match=f"not in the manifest of {tmp_path}"):
        source_service.master_retrieved_at(tmp_path)


def test_parser_takes_master_folder_and_refuses_the_old_cache_option(tmp_path, capsys):
    parser = cli.build_parser()

    assert parser.parse_args([]).master_folder == Path("data/raw/airports")
    assert parser.parse_args(["--master-folder", str(tmp_path)]).master_folder == tmp_path
    assert parser.parse_args(["--refresh-master"]).refresh_master is True
    with pytest.raises(SystemExit):
        parser.parse_args(["--master-cache", str(tmp_path / "master.zip")])
    assert "--master-cache" in capsys.readouterr().err
    assert AirportLocationOptions().master_folder == Path("data/raw/airports")


def test_use_case_downloads_into_the_folder_then_loads_and_stamps_from_it(tmp_path):
    folder = tmp_path / "airports"
    sources = [AirportSource("t100", tmp_path / "t100", ("2021",))]
    master = pd.DataFrame({"AIRPORT_ID": [1]})
    observed = pd.DataFrame({"x": [1]})
    events = []

    def download_master(path, *, refresh):
        events.append(("download", path, refresh))
        return "downloaded"

    def build_dimension(seen_observed, seen_master, *, retrieved_at):
        events.append(("build", retrieved_at))
        assert seen_observed is observed
        assert seen_master is master
        return pd.DataFrame({"airport_key": ["id:1"]})

    dependencies = AirportDependencies(
        discover=lambda inputs: sources,
        download_master=download_master,
        collect=lambda found, *, chunksize: (observed, 7),
        load_master=lambda path: events.append(("load", path)) or master,
        retrieved_at=lambda path: events.append(("stamp", path)) or "STAMP",
        build_dimension=build_dimension,
        report_discovery=lambda count: events.append(("discovery", count)),
        report_master=lambda action, path: events.append(("report", action, path)),
    )
    options = AirportLocationOptions(master_folder=folder, refresh_master=True)

    airports, periods, rows, action = run_airport_location_analysis(options, dependencies)

    assert list(airports["airport_key"]) == ["id:1"]
    assert (periods, rows, action) == (1, 7, "downloaded")
    assert events == [
        ("discovery", 1),
        ("download", folder, True),
        ("report", "downloaded", folder),
        ("load", folder),
        ("stamp", folder),
        ("build", "STAMP"),
    ]


def load_root_script():
    spec = importlib.util.spec_from_file_location(
        "root_script_build_airport_locations", REPO_ROOT / "build_airport_locations.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_root_script_exposes_the_wrappers_and_none_of_the_deleted_names():
    script = load_root_script()

    for name in (
        "main",
        "build_parser",
        "discover_files",
        "collect_observed_airports",
        "load_master_coordinate",
        "download_master_coordinate",
        "build_airport_dimension",
    ):
        assert callable(getattr(script, name)), name
    for name in (
        "BTS_FORM_URL",
        "MASTER_FIELDS",
        "MasterDownloadDependencies",
        "default_form_params",
        "download_raw_master_coordinate",
        "hidden_fields",
        "valid_master_archive",
        "MasterArchiveFetch",
        "master_download_dependencies",
        "BTS_FORM_PARAMS",
        "_hidden_fields",
        "_valid_master_archive",
    ):
        assert not hasattr(script, name), name


def test_root_script_runs_end_to_end_on_synthetic_folders(master_folder, tmp_path, capsys):
    t100 = tmp_path / "t100"
    db1b = tmp_path / "db1b"
    write_table(
        t100,
        "2021",
        T100_SCHEMA,
        [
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
        ],
    )
    write_table(
        db1b,
        "2022Q1",
        DB1B_SCHEMA,
        [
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
        ],
    )
    output = tmp_path / "out" / "airports.xlsx"
    diagnostics_path = tmp_path / "out" / "diagnostics.json"

    status = load_root_script().main(
        [
            "--input",
            str(t100),
            str(db1b),
            "--master-folder",
            str(master_folder),
            "--output",
            str(output),
            "--diagnostics",
            str(diagnostics_path),
        ]
    )

    assert status == 0
    airports = pd.read_excel(output)
    assert sorted(airports["bts_airport_id"]) == [11298, 12892]
    dfw = airports[airports["bts_airport_id"].eq(11298)].iloc[0]
    assert dfw["airport_code"] == "DFW"
    assert dfw["country_iso"] == "US"
    assert dfw["state_code"] == "TX"
    assert dfw["location_status"] == "matched"
    assert dfw["source_retrieved_at_utc"] == DOWNLOADED_AT
    lax = airports[airports["bts_airport_id"].eq(12892)].iloc[0]
    assert lax["location_status"] == "matched_missing_coordinates"
    diagnostics = json.loads(diagnostics_path.read_text(encoding="utf-8"))
    assert diagnostics["master_coordinate_action"] == "reused"
    assert diagnostics["master_coordinate_folder"] == str(master_folder.resolve())
    assert "master_coordinate_cache" not in diagnostics
    assert diagnostics["airport_rows"] == 2
    assert "BTS Master Coordinate: reused" in capsys.readouterr().out
