import io
import zipfile

import pyarrow as pa
import pytest

from airline_research.ingestion import db1b
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.db1b.schema import DB1B_SCHEMA

REAL_HEADER = (
    "ItinID,MktID,MktCoupons,Year,Quarter,OriginAirportID,OriginAirportSeqID,"
    "OriginCityMarketID,Origin,OriginCountry,OriginStateFips,OriginState,OriginStateName,"
    "OriginWac,DestAirportID,DestAirportSeqID,DestCityMarketID,Dest,DestCountry,"
    "DestStateFips,DestState,DestStateName,DestWac,AirportGroup,WacGroup,TkCarrierChange,"
    "TkCarrierGroup,OpCarrierChange,OpCarrierGroup,RPCarrier,TkCarrier,OpCarrier,BulkFare,"
    "Passengers,MktFare,MktDistance,MktDistanceGroup,MktMilesFlown,NonStopMiles,"
    "ItinGeoType,MktGeoType"
).split(",")


def row(itin: int, year: int, quarter: int, fare: str) -> str:
    return (
        f'{itin},{itin}01,1,{year},{quarter},14100,1410005,34100,"PHL","US","42","PA",'
        '"Pennsylvania",23,12892,1289208,32575,"LAX","US","06","CA","California",91,'
        '"PHL:LAX","23:91",0.00,"AA",0.00,"AA","AA","AA","AA",0.00,3.00,'
        f"{fare},2402.00,5,2402.00,2402.00,2,2,"
    )


def make_zip(year: int, quarter: int) -> bytes:
    header = ",".join(f'"{name}"' for name in REAL_HEADER) + ","
    rows = [row(1, year, quarter, "64.00"), row(2, year, quarter, "")]
    csv = "\n".join([header, *rows]) + "\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"DB1BMarket_{year}_{quarter}.csv", csv)
        archive.writestr("readme.html", "<html></html>")
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        return None

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            yield self.body[i : i + size]


class FakeSession:
    def __init__(self):
        self.urls: list[str] = []

    def get(self, url, **kwargs):
        assert kwargs.get("stream") is True
        self.urls.append(url)
        stem = url.rsplit("DB1BMarket_", 1)[1].removesuffix(".zip")
        year, quarter = stem.split("_")
        return FakeResponse(make_zip(int(year), int(quarter)))


def test_schema_pins_real_header_and_types():
    assert DB1B_SCHEMA.names == REAL_HEADER
    assert len(DB1B_SCHEMA) == 41
    types = {f.name: f.type for f in DB1B_SCHEMA}
    assert types["ItinID"] == pa.int64()
    assert types["Year"] == pa.int32()
    assert types["MktFare"] == pa.float64()
    assert types["OriginStateFips"] == pa.string()
    assert types["TkCarrier"] == pa.string()


def test_download_leaves_parquet_and_manifest_without_zip(tmp_path):
    folder = tmp_path / "db1b"
    fetched = db1b.download_db1b(folder, start="2021Q1", end="2021Q2", session=FakeSession())

    assert fetched == ["2021Q1", "2021Q2"]
    assert (folder / "2021Q1.parquet").is_file()
    assert (folder / "2021Q2.parquet").is_file()
    assert set(read_manifest(folder)) == {"2021Q1", "2021Q2"}
    assert read_manifest(folder)["2021Q1"].rows == 2
    leftovers = sorted(p.name for p in folder.rglob("*") if p.is_file())
    assert leftovers == ["2021Q1.parquet", "2021Q2.parquet", "manifest.json"]
    assert not list(folder.rglob("*.zip"))
    assert not [p for p in folder.iterdir() if p.is_dir()]


def test_second_call_fetches_nothing_for_recorded_periods(tmp_path):
    folder = tmp_path / "db1b"
    first = FakeSession()
    db1b.download_db1b(folder, start="2021Q1", end="2021Q2", session=first)
    second = FakeSession()
    fetched = db1b.download_db1b(folder, start="2021Q1", end="2021Q3", session=second)

    assert fetched == ["2021Q3"]
    assert len(second.urls) == 1
    assert second.urls[0].endswith("DB1BMarket_2021_3.zip")


def test_failed_conversion_leaves_no_zip_or_record(tmp_path):
    folder = tmp_path / "db1b"

    class BadSession(FakeSession):
        def get(self, url, **kwargs):
            return FakeResponse(b"not a zip")

    with pytest.raises(Exception):  # noqa: B017
        db1b.download_db1b(folder, start="2021Q1", end="2021Q1", session=BadSession())

    assert read_manifest(folder) == {}
    assert not [p for p in folder.rglob("*") if p.is_file()]


def test_read_returns_requested_columns_in_schema_types(tmp_path):
    folder = tmp_path / "db1b"
    db1b.download_db1b(folder, start="2021Q1", end="2021Q2", session=FakeSession())

    frame = db1b.read_db1b(folder, ["2021Q1", "2021Q2"], ["Quarter", "MktFare", "Origin"])

    assert list(frame.columns) == ["Quarter", "MktFare", "Origin"]
    assert len(frame) == 4
    assert sorted(frame["Quarter"].unique()) == [1, 2]
    assert frame["MktFare"].isna().sum() == 2
    assert str(frame["Quarter"].dtype) == "int32"


def test_read_without_columns_returns_all(tmp_path):
    folder = tmp_path / "db1b"
    db1b.download_db1b(folder, start="2021Q1", end="2021Q1", session=FakeSession())

    assert list(db1b.read_db1b(folder, ["2021Q1"]).columns) == REAL_HEADER


def test_read_names_period_missing_from_manifest(tmp_path):
    folder = tmp_path / "db1b"
    db1b.download_db1b(folder, start="2021Q1", end="2021Q1", session=FakeSession())

    with pytest.raises(ValueError, match="2021Q4"):
        db1b.read_db1b(folder, ["2021Q1", "2021Q4"])


def test_default_folder_is_raw_dir_db1b(tmp_path, monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.db1b.download.raw_dir", lambda: tmp_path)

    db1b.download_db1b(start="2021Q1", end="2021Q1", session=FakeSession())

    assert (tmp_path / "db1b" / "2021Q1.parquet").is_file()


def test_read_no_periods_returns_empty_frame_with_requested_columns(tmp_path):
    frame = db1b.read_db1b(tmp_path, [], ["Year"])

    assert list(frame.columns) == ["Year"]
    assert frame.empty
