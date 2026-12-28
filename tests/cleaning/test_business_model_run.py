"""The business_model run function writes the carrier-year metrics table and CBD template."""

import shutil
import socket
from unittest.mock import MagicMock

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_volume_storage import FakeFiles

from airline_research import storage
from airline_research.cleaning import output
from airline_research.cleaning.business_model import build_raw_metrics, run_business_model
from airline_research.cleaning.business_model import run as run_module
from airline_research.cleaning.output import read_table
from airline_research.ingestion.b43 import B43_SCHEMA
from airline_research.ingestion.common.manifest import read_manifest, record_period
from airline_research.ingestion.custom import ingest_custom
from airline_research.ingestion.custom.schema import CBD_SCHEMA
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.on_time import MARKETING_SCHEMA
from airline_research.ingestion.p6 import P6_SCHEMA
from airline_research.ingestion.p10 import P10_SCHEMA
from airline_research.ingestion.p12 import P12_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.util.paths import on_time_volume_dir

TABLE = "carrier_year_raw_metrics"
TEMPLATE = "airport_cbd_distance_template"
YEARS = (2019, 2024)
AIRPORTS = ("ATL", "BOS", "CLT", "DEN", "EWR")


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


def segments(year):
    def leg(carrier, origin, departures):
        return {
            "YEAR": year,
            "CLASS": "F",
            "UNIQUE_CARRIER": carrier,
            "UNIQUE_CARRIER_NAME": carrier,
            "ORIGIN": origin,
            "DEST": "ORD",
            "DEPARTURES_PERFORMED": departures,
            "SEATS": departures * 10,
            "PASSENGERS": departures * 8,
            "DISTANCE": 600.0,
            "AIR_TIME": departures * 90,
        }

    # AA sits on the default departure minimum and DL just under it.
    return [leg("AA", airport, 200.0) for airport in AIRPORTS] + [leg("DL", "ATL", 999.0)]


def fare(year, quarter):
    return {
        "Year": year,
        "Quarter": quarter,
        "OriginCountry": "US",
        "DestCountry": "US",
        "TkCarrier": "AA",
        "RPCarrier": "AA",
        "OpCarrier": "AA",
        "MktFare": 100.0 * quarter,
        "Passengers": 1.0,
    }


def flight(year, month, marketing, late):
    return {
        "Year": year,
        "Month": month,
        "Marketing_Airline_Network": marketing,
        "Operating_Airline": "AA",
        "DepDel15": late,
        "ArrDel15": late,
        "Cancelled": 0.0,
        "Diverted": 0.0,
    }


def filing(year, quarter, **values):
    return {
        "YEAR": year,
        "QUARTER": quarter,
        "UNIQUE_CARRIER": "AA",
        "UNIQUE_CARRIER_NAME": "AA",
        "REGION": "D",
        **values,
    }


def write_sources(raw):
    """Every source for both years, with 2024 one quarter and one month short."""
    write_periods(raw / "t100", T100_SCHEMA, {str(year): segments(year) for year in YEARS})
    write_periods(
        raw / "db1b",
        DB1B_SCHEMA,
        {
            f"{year}Q{quarter}": [fare(year, quarter)]
            for year, quarters in zip(YEARS, (4, 3), strict=True)
            for quarter in range(1, quarters + 1)
        },
    )
    write_periods(
        raw / "on_time",
        MARKETING_SCHEMA,
        {
            # The late flight marketed by DL counts only on the operating basis.
            f"{year}-{month:02}": [flight(year, month, "AA", 0.0), flight(year, month, "DL", 1.0)]
            for year, months in zip(YEARS, (12, 11), strict=True)
            for month in range(1, months + 1)
        },
    )
    money = {"OP_EXPENSES": 100.0, "TRANS_REV_PAX": 50.0, "OP_REVENUES": 120.0}
    for name, schema, values in (
        ("p12", P12_SCHEMA, money | {"PROP_BAG": 5.0, "RES_CANCEL_FEES": 3.0}),
        ("p6", P6_SCHEMA, {"SALARIES_BENEFITS": 10.0}),
    ):
        write_periods(
            raw / name,
            schema,
            {str(year): [filing(year, q, **values) for q in range(1, 5)] for year in YEARS},
        )
    staff = {"TOTAL": 500, "PILOTS_COPILOTS": 30, "OTHER_FLT_PERS": 80}
    write_periods(
        raw / "p10",
        P10_SCHEMA,
        {
            str(year): [
                {"YEAR": year, "UNIQUE_CARRIER": "AA", "UNIQUE_CARRIER_NAME": "AA", "ENTITY": "D"}
                | staff
            ]
            for year in YEARS
        },
    )
    write_periods(
        raw / "b43",
        B43_SCHEMA,
        {
            str(year): [
                {"YEAR": year, "UNIQUE_CARRIER": "AA", "TAIL_NUMBER": "N1", "MODEL": "B737-800"}
            ]
            for year in YEARS
        },
    )
    custom = raw / "custom"
    custom.mkdir()
    lines = [",".join(CBD_SCHEMA.names)]
    lines += [f"AA,,{year},{airport},1.0,10.0,7,,,," for year in YEARS for airport in AIRPORTS]
    csv = custom / "airport_cbd_distances.csv"
    csv.write_text("\n".join(lines) + "\n")
    ingest_custom(csv, custom)


def volume_of(folder):
    """A fake volume that has the months of the On-Time ``folder`` published."""
    files = FakeFiles()
    for period, record in read_manifest(folder).items():
        storage.upload_data_file(files, folder / record.file, record, on_time_volume_dir(period))
    return files


def default_metrics(on_time="data/raw/on_time"):
    """The preparation of the sources under data/raw with every setting left at its default."""
    sources = {
        f"{name}_inputs": (f"data/raw/{name}",)
        for name in ("t100", "db1b", "p12", "p6", "p10", "b43")
    }
    return build_raw_metrics(**sources, ontime_inputs=(on_time,), cbd_folder="data/raw/custom")[0]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the run function opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture
def raw(tmp_path, monkeypatch):
    """The raw folder under ``tmp_path``, which is also the working directory."""
    monkeypatch.chdir(tmp_path)
    return tmp_path / "data" / "raw"


def test_no_arguments_reads_on_time_from_the_volume(tmp_path, raw, monkeypatch):
    write_sources(raw)
    published = tmp_path / "published"
    shutil.move(raw / "on_time", published)
    # The volume must hold every month from 2021-01 on; 2026 is past every other source.
    later = [f"{year}-{month:02}" for year in (2021, 2022, 2023, 2025) for month in range(1, 13)]
    for period in [*later, "2024-12", "2026-01"]:
        year, month = map(int, period.split("-"))
        row = flight(year, month, "AA", 1.0)
        if period == "2024-12":
            row["Operating_Airline"] = "XX"  # leaves AA one month short of 2024
        write_periods(tmp_path / period, MARKETING_SCHEMA, {period: [row]})
        record = read_manifest(tmp_path / period)[period]
        record_period(
            published,
            period,
            tmp_path / period / record.file,
            rows=1,
            url="synthetic",
            downloaded_at="2024-01-01",
        )
    client = MagicMock(files=volume_of(published))
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", lambda: client)
    cleaned = tmp_path / "cleaned"
    monkeypatch.setattr(run_module, "raw_dir", lambda: raw)
    monkeypatch.setattr(output, "cleaned_dir", lambda: cleaned)

    paths = run_business_model()

    assert paths == {
        name: cleaned / "business_model" / f"{name}.parquet" for name in (TABLE, TEMPLATE)
    }
    written = read_table("business_model", TABLE, base_dir=cleaned)
    pd.testing.assert_frame_equal(written, default_metrics(published), check_exact=True)
    # Every source reached the table, and the default thresholds took effect.
    assert written["carrier"].tolist() == ["AA", "AA"]
    assert written["year"].tolist() == list(YEARS)
    assert written.iloc[0].notna().all()
    assert written["departure_punctuality_pct"].iloc[0] == 50.0
    assert (
        written[["average_fare_including_ancillary_usd", "departure_punctuality_pct"]]
        .iloc[1]
        .isna()
        .all()
    )


@pytest.mark.parametrize("with_raw_folder", [True, False], ids=["raw folder", "default raw"])
def test_on_time_dir_is_the_only_on_time_read(tmp_path, raw, monkeypatch, with_raw_folder):
    write_sources(raw)
    local = tmp_path / "local_on_time"
    shutil.copytree(raw / "on_time", local)
    shutil.rmtree(raw / "on_time")
    write_periods(
        raw / "on_time",
        MARKETING_SCHEMA,
        {f"2019-{month:02}": [flight(2019, month, "AA", 1.0)] for month in range(1, 13)},
    )
    monkeypatch.setattr(run_module, "raw_dir", lambda: raw)

    run_business_model(
        raw_folder=raw if with_raw_folder else None,
        base_dir=tmp_path / "out",
        on_time_dir=local,
    )

    written = read_table("business_model", TABLE, base_dir=tmp_path / "out")
    pd.testing.assert_frame_equal(written, default_metrics(local), check_exact=True)
    assert written["departure_punctuality_pct"].iloc[0] == 50.0


def test_the_template_lists_each_carrier_years_top_airports(tmp_path, raw):
    write_sources(raw)

    run_business_model(raw_folder=raw, base_dir=tmp_path / "out")

    written = read_table("business_model", TEMPLATE, base_dir=tmp_path / "out")
    assert written.columns.tolist() == [
        "carrier",
        "carrier_name",
        "year",
        "airport",
        "airport_rank",
        "departures",
        "distance_to_cbd_miles",
        "notes",
    ]
    assert written[["carrier", "year", "airport"]].values.tolist() == [
        ["AA", year, airport] for year in YEARS for airport in AIRPORTS
    ]
    assert written["airport_rank"].tolist() == [1, 2, 3, 4, 5] * len(YEARS)
    assert written["departures"].tolist() == [200.0] * len(written)
    assert written["distance_to_cbd_miles"].isna().all()
    assert written["notes"].tolist() == [""] * len(written)


def test_a_failed_preparation_leaves_the_earlier_tables(tmp_path):
    raw, out = tmp_path / "raw", tmp_path / "out"
    write_periods(raw / "t100", T100_SCHEMA, {"2019": segments(2019)})
    paths = run_business_model(raw_folder=raw, base_dir=out)
    earlier = {name: path.read_bytes() for name, path in paths.items()}
    without_fare = pa.schema([field for field in DB1B_SCHEMA if field.name != "MktFare"])
    write_periods(raw / "db1b", without_fare, {"2019Q1": [fare(2019, 1)]})

    with pytest.raises(pa.ArrowInvalid, match="MktFare"):
        run_business_model(raw_folder=raw, base_dir=out)

    assert {name: path.read_bytes() for name, path in paths.items()} == earlier


def test_absent_optional_folders_leave_their_measures_missing(tmp_path, raw):
    write_periods(raw / "t100", T100_SCHEMA, {str(year): segments(year) for year in YEARS})

    run_business_model(raw_folder=raw, base_dir=tmp_path / "out")

    written = read_table("business_model", TABLE, base_dir=tmp_path / "out")
    pd.testing.assert_frame_equal(written, default_metrics(), check_exact=True)


def test_missing_t100_raises_and_writes_no_table(tmp_path):
    with pytest.raises(FileNotFoundError, match="No T-100 files"):
        run_business_model(raw_folder=tmp_path / "raw", base_dir=tmp_path / "out")

    assert not (tmp_path / "out").exists()


def test_a_file_without_a_needed_column_raises_and_writes_no_table(tmp_path):
    raw = tmp_path / "raw"
    write_periods(raw / "t100", T100_SCHEMA, {"2019": segments(2019)})
    without_fare = pa.schema([field for field in DB1B_SCHEMA if field.name != "MktFare"])
    write_periods(raw / "db1b", without_fare, {"2019Q1": [fare(2019, 1)]})

    with pytest.raises(pa.ArrowInvalid, match="MktFare"):
        run_business_model(raw_folder=raw, base_dir=tmp_path / "out")

    assert not (tmp_path / "out").exists()
