import io
import zipfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.ingestion import t100
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.t100.schema import T100_SCHEMA

EXPECTED_TYPES = {
    "DEPARTURES_SCHEDULED": pa.float64(),
    "DEPARTURES_PERFORMED": pa.float64(),
    "PAYLOAD": pa.float64(),
    "SEATS": pa.float64(),
    "PASSENGERS": pa.float64(),
    "FREIGHT": pa.float64(),
    "MAIL": pa.float64(),
    "DISTANCE": pa.float64(),
    "RAMP_TO_RAMP": pa.float64(),
    "AIR_TIME": pa.float64(),
    "UNIQUE_CARRIER": pa.string(),
    "AIRLINE_ID": pa.int64(),
    "UNIQUE_CARRIER_NAME": pa.string(),
    "UNIQUE_CARRIER_ENTITY": pa.string(),
    "REGION": pa.string(),
    "CARRIER": pa.string(),
    "CARRIER_NAME": pa.string(),
    "CARRIER_GROUP": pa.int64(),
    "CARRIER_GROUP_NEW": pa.int64(),
    "ORIGIN_AIRPORT_ID": pa.int64(),
    "ORIGIN_AIRPORT_SEQ_ID": pa.int64(),
    "ORIGIN_CITY_MARKET_ID": pa.int64(),
    "ORIGIN": pa.string(),
    "ORIGIN_CITY_NAME": pa.string(),
    "ORIGIN_STATE_ABR": pa.string(),
    "ORIGIN_STATE_FIPS": pa.string(),
    "ORIGIN_STATE_NM": pa.string(),
    "ORIGIN_WAC": pa.int64(),
    "DEST_AIRPORT_ID": pa.int64(),
    "DEST_AIRPORT_SEQ_ID": pa.int64(),
    "DEST_CITY_MARKET_ID": pa.int64(),
    "DEST": pa.string(),
    "DEST_CITY_NAME": pa.string(),
    "DEST_STATE_ABR": pa.string(),
    "DEST_STATE_FIPS": pa.string(),
    "DEST_STATE_NM": pa.string(),
    "DEST_WAC": pa.int64(),
    "AIRCRAFT_GROUP": pa.int64(),
    "AIRCRAFT_TYPE": pa.string(),
    "AIRCRAFT_CONFIG": pa.int64(),
    "YEAR": pa.int32(),
    "QUARTER": pa.int32(),
    "MONTH": pa.int32(),
    "DISTANCE_GROUP": pa.int32(),
    "CLASS": pa.string(),
}
REAL_HEADER = list(EXPECTED_TYPES)

FORM_PAGE = (
    '<form name="Form1">'
    '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="vs&amp;1" />'
    '<input type="hidden" name="__VIEWSTATEGENERATOR" id="__VIEWSTATEGENERATOR" value="gen" />'
    '<input type="hidden" name="__EVENTVALIDATION" id="__EVENTVALIDATION" value="ev" />'
    "</form>"
)


def row(year: int, passengers: str) -> str:
    return (
        f"1.00,1.00,0.00,76.00,{passengers},0.00,0.00,1000.00,90.00,80.00,"
        '4B,21599,"Boutique Air",01177,D,4B,"Boutique Air",1,6,11298,1129806,30194,'
        '"DFW","Dallas/Fort Worth, TX",TX,48,Texas,74,12892,1289208,32575,'
        '"LAX","Los Angeles, CA",CA,06,California,91,4,058,1,'
        f"{year},3,9,2,F"
    )


def make_zip(year: int) -> bytes:
    rows = [row(year, "10.00"), row(year, "")]
    csv = "\n".join([",".join(REAL_HEADER), *rows]) + "\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("T_T100D_SEGMENT_US_CARRIER_ONLY.csv", csv)
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, body: bytes = b"", text: str = "", url: str = ""):
        self.body = body
        self.text = text
        self.url = url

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
        self.gets: list[dict] = []
        self.posts: list[dict] = []

    def get(self, url, **kwargs):
        self.gets.append({"url": url, **kwargs})
        return FakeResponse(text=FORM_PAGE, url=url + "?landing")

    def post(self, url, **kwargs):
        assert kwargs.get("stream") is True
        self.posts.append({"url": url, **kwargs})
        return FakeResponse(body=make_zip(int(kwargs["data"]["cboYear"])))


def test_schema_pins_every_column_name_and_type():
    assert T100_SCHEMA.names == REAL_HEADER
    assert len(T100_SCHEMA) == 45
    assert {f.name: f.type for f in T100_SCHEMA} == EXPECTED_TYPES


def test_download_leaves_parquet_and_manifest_without_zip(tmp_path):
    folder = tmp_path / "t100"
    fetched = t100.download_t100(folder, start="2021", end="2022", session=FakeSession())

    assert fetched == ["2021", "2022"]
    assert set(read_manifest(folder)) == {"2021", "2022"}
    assert read_manifest(folder)["2021"].rows == 2
    leftovers = sorted(p.name for p in folder.rglob("*") if p.is_file())
    assert leftovers == ["2021.parquet", "2022.parquet", "manifest.json"]
    assert not [p for p in folder.iterdir() if p.is_dir()]
    assert pq.read_schema(folder / "2021.parquet").equals(T100_SCHEMA)


def test_form_flow_posts_state_from_landing_page_for_the_year(tmp_path):
    session = FakeSession()
    t100.download_t100(tmp_path / "t100", start="2022", end="2022", session=session)

    (post,) = session.posts
    data = post["data"]
    assert data["__VIEWSTATE"] == "vs&1"
    assert data["__VIEWSTATEGENERATOR"] == "gen"
    assert data["__EVENTVALIDATION"] == "ev"
    assert data["cboYear"] == "2022"
    assert data["cboPeriod"] == "All"
    assert data["chkAllVars"] == "on"
    assert post["headers"] == {"Referer": session.gets[0]["url"] + "?landing"}
    assert post["params"] == session.gets[0]["params"]


def test_second_call_fetches_nothing_for_recorded_years(tmp_path):
    folder = tmp_path / "t100"
    t100.download_t100(folder, start="2021", end="2022", session=FakeSession())
    second = FakeSession()
    fetched = t100.download_t100(folder, start="2021", end="2023", session=second)

    assert fetched == ["2023"]
    assert [p["data"]["cboYear"] for p in second.posts] == ["2023"]
    assert len(second.gets) == 1


def test_failed_conversion_leaves_no_zip_or_record(tmp_path):
    folder = tmp_path / "t100"

    class BadSession(FakeSession):
        def post(self, url, **kwargs):
            return FakeResponse(body=b"not a zip")

    with pytest.raises(Exception):  # noqa: B017
        t100.download_t100(folder, start="2021", end="2021", session=BadSession())

    assert read_manifest(folder) == {}
    assert not [p for p in folder.rglob("*") if p.is_file()]


def test_read_returns_requested_columns_in_schema_types(tmp_path):
    folder = tmp_path / "t100"
    t100.download_t100(folder, start="2021", end="2022", session=FakeSession())

    frame = t100.read_t100(folder, ["2021", "2022"], ["YEAR", "PASSENGERS", "AIRCRAFT_TYPE"])

    assert list(frame.columns) == ["YEAR", "PASSENGERS", "AIRCRAFT_TYPE"]
    assert len(frame) == 4
    assert sorted(frame["YEAR"].unique()) == [2021, 2022]
    assert frame["PASSENGERS"].isna().sum() == 2
    assert str(frame["YEAR"].dtype) == "int32"
    assert set(frame["AIRCRAFT_TYPE"]) == {"058"}


def test_read_without_columns_returns_all(tmp_path):
    folder = tmp_path / "t100"
    t100.download_t100(folder, start="2021", end="2021", session=FakeSession())

    assert list(t100.read_t100(folder, ["2021"]).columns) == REAL_HEADER


def test_read_names_period_missing_from_manifest(tmp_path):
    folder = tmp_path / "t100"
    t100.download_t100(folder, start="2021", end="2021", session=FakeSession())

    with pytest.raises(ValueError, match="2024"):
        t100.read_t100(folder, ["2021", "2024"])


def test_default_folder_is_raw_dir_t100(tmp_path, monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.t100.download.raw_dir", lambda: tmp_path)

    t100.download_t100(start="2021", end="2021", session=FakeSession())

    assert (tmp_path / "t100" / "2021.parquet").is_file()


def test_read_no_periods_returns_empty_frame_with_requested_columns(tmp_path):
    frame = t100.read_t100(tmp_path, [], ["YEAR"])

    assert list(frame.columns) == ["YEAR"]
    assert frame.empty
