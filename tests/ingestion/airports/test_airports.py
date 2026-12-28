import hashlib
import io
import zipfile

import pyarrow as pa
import pytest

from airline_research.ingestion import airports
from airline_research.ingestion.airports.schema import MASTER_SCHEMA
from airline_research.ingestion.common.manifest import read_manifest

EXPECTED_TYPES = {
    "AIRPORT_SEQ_ID": pa.int64(),
    "AIRPORT_ID": pa.int64(),
    "AIRPORT": pa.string(),
    "DISPLAY_AIRPORT_NAME": pa.string(),
    "DISPLAY_AIRPORT_CITY_NAME_FULL": pa.string(),
    "AIRPORT_WAC": pa.int64(),
    "AIRPORT_COUNTRY_NAME": pa.string(),
    "AIRPORT_COUNTRY_CODE_ISO": pa.string(),
    "AIRPORT_STATE_NAME": pa.string(),
    "AIRPORT_STATE_CODE": pa.string(),
    "AIRPORT_STATE_FIPS": pa.string(),
    "CITY_MARKET_ID": pa.int64(),
    "DISPLAY_CITY_MARKET_NAME_FULL": pa.string(),
    "LATITUDE": pa.float64(),
    "LONGITUDE": pa.float64(),
    "UTC_LOCAL_TIME_VARIATION": pa.string(),
    "AIRPORT_START_DATE": pa.string(),
    "AIRPORT_THRU_DATE": pa.string(),
    "AIRPORT_IS_CLOSED": pa.int64(),
    "AIRPORT_IS_LATEST": pa.int64(),
}
REAL_HEADER = list(EXPECTED_TYPES)

FORM_PAGE = (
    '<form name="Form1">'
    '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="vs&amp;1" />'
    '<input type="hidden" name="__VIEWSTATEGENERATOR" id="__VIEWSTATEGENERATOR" value="gen" />'
    '<input type="hidden" name="__EVENTVALIDATION" id="__EVENTVALIDATION" value="ev" />'
    "</form>"
)

ROW_US = (
    '1000101,10001,01A,Afognak Lake Airport,"Afognak Lake, AK",1,United States,US,Alaska,AK,'
    '02,30001,"Afognak Lake, AK",58.10944444,-152.90666667,-0500,7/1/2007 12:00:00 AM,,0,1'
)
ROW_UNKNOWN = (
    '9999901,99999,ZZZ,Nowhere,"Nowhere",977,Atlantis,,,,,99999,"Nowhere",,,,'
    "1/1/2000 12:00:00 AM,6/30/2011 12:00:00 AM,1,0"
)


def make_zip(rows: tuple[str, ...] = (ROW_US, ROW_UNKNOWN)) -> bytes:
    csv = "\n".join([",".join(REAL_HEADER), *rows]) + "\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("T_MASTER_CORD.csv", csv)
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
    def __init__(self, rows: tuple[str, ...] = (ROW_US, ROW_UNKNOWN)):
        self.rows = rows
        self.headers: dict[str, str] = {}
        self.gets: list[dict] = []
        self.posts: list[dict] = []

    def get(self, url, **kwargs):
        self.gets.append({"url": url, **kwargs})
        return FakeResponse(text=FORM_PAGE, url=url + "?landing")

    def post(self, url, **kwargs):
        assert kwargs.get("stream") is True
        self.posts.append({"url": url, **kwargs})
        return FakeResponse(body=make_zip(self.rows))


class BadSession(FakeSession):
    def post(self, url, **kwargs):
        return FakeResponse(body=b"not a zip")


def files_under(folder):
    return sorted(p.name for p in folder.rglob("*") if p.is_file())


def test_schema_pins_every_column_name_and_type():
    assert MASTER_SCHEMA.names == REAL_HEADER
    assert len(MASTER_SCHEMA) == 20
    assert {f.name: f.type for f in MASTER_SCHEMA} == EXPECTED_TYPES


def test_download_leaves_only_parquet_and_manifest_without_zip(tmp_path):
    folder = tmp_path / "airports"

    fetched = airports.download_master(folder, session=FakeSession())

    assert fetched == ["master"]
    assert files_under(folder) == ["manifest.json", "master.parquet"]
    assert not [p for p in folder.iterdir() if p.is_dir()]
    record = read_manifest(folder)["master"]
    assert record.rows == 2
    assert record.file == "master.parquet"
    assert record.downloaded_at
    assert airports.read_master(folder).shape == (2, 20)


def test_form_flow_posts_state_all_twenty_fields_and_user_agent(tmp_path):
    session = FakeSession()
    airports.download_master(tmp_path / "airports", session=session)

    (post,) = session.posts
    data = post["data"]
    assert data["__VIEWSTATE"] == "vs&1"
    assert data["__VIEWSTATEGENERATOR"] == "gen"
    assert data["__EVENTVALIDATION"] == "ev"
    assert {data[k] for k in ("cboGeography", "cboYear", "cboPeriod")} == {"All"}
    assert data["btnDownload"] == "Download"
    assert {name: data[name] for name in REAL_HEADER} == dict.fromkeys(REAL_HEADER, "on")
    assert post["headers"] == {"Referer": session.gets[0]["url"] + "?landing"}
    assert post["params"] == session.gets[0]["params"] == {"gnoyr_VQ": "FLL", "QO_fu146_anzr": ""}
    assert session.headers["User-Agent"] == "EconResearch-AirportLocations/1.0 (BTS public data)"


def test_second_call_without_refresh_fetches_nothing_and_keeps_file(tmp_path):
    folder = tmp_path / "airports"
    airports.download_master(folder, session=FakeSession())
    before = (folder / "master.parquet").read_bytes()
    manifest_before = (folder / "manifest.json").read_text()
    second = FakeSession(rows=(ROW_US,))

    fetched = airports.download_master(folder, session=second)

    assert fetched == []
    assert second.gets == [] and second.posts == []
    assert (folder / "master.parquet").read_bytes() == before
    assert (folder / "manifest.json").read_text() == manifest_before


def test_refresh_replaces_file_and_entry_in_place(tmp_path):
    folder = tmp_path / "airports"
    airports.download_master(folder, session=FakeSession())
    old = read_manifest(folder)["master"]
    refreshed = FakeSession(rows=(ROW_US,))

    fetched = airports.download_master(folder, refresh=True, session=refreshed)

    assert fetched == ["master"]
    assert len(refreshed.posts) == 1
    new = read_manifest(folder)["master"]
    assert (old.rows, new.rows) == (2, 1)
    assert new.sha256 != old.sha256
    assert new.downloaded_at >= old.downloaded_at
    assert len(airports.read_master(folder)) == 1
    assert files_under(folder) == ["manifest.json", "master.parquet"]
    assert list(read_manifest(folder)) == ["master"]


def test_refreshed_entry_holds_the_sha256_of_its_zip(tmp_path):
    folder = tmp_path / "airports"
    airports.download_master(folder, session=FakeSession())
    served = make_zip((ROW_US,))

    class FixedZipSession(FakeSession):
        def post(self, url, **kwargs):
            return FakeResponse(body=served)

    airports.download_master(folder, refresh=True, session=FixedZipSession())

    assert read_manifest(folder)["master"].source_sha256 == hashlib.sha256(served).hexdigest()


def test_refresh_without_existing_file_just_downloads(tmp_path):
    folder = tmp_path / "airports"

    assert airports.download_master(folder, refresh=True, session=FakeSession()) == ["master"]
    assert files_under(folder) == ["manifest.json", "master.parquet"]


def test_failed_refresh_keeps_previous_file_and_entry(tmp_path):
    folder = tmp_path / "airports"
    airports.download_master(folder, session=FakeSession())
    old = read_manifest(folder)["master"]
    before = (folder / "master.parquet").read_bytes()

    with pytest.raises(zipfile.BadZipFile):
        airports.download_master(folder, refresh=True, session=BadSession())

    assert read_manifest(folder)["master"] == old
    assert (folder / "master.parquet").read_bytes() == before
    assert files_under(folder) == ["manifest.json", "master.parquet"]
    assert len(airports.read_master(folder)) == 2


def test_failed_first_download_leaves_no_zip_or_record(tmp_path):
    folder = tmp_path / "airports"

    with pytest.raises(zipfile.BadZipFile):
        airports.download_master(folder, session=BadSession())

    assert read_manifest(folder) == {}
    assert files_under(folder) == []


def test_read_returns_only_requested_columns_in_schema_types(tmp_path):
    folder = tmp_path / "airports"
    airports.download_master(folder, session=FakeSession())
    subset = ["AIRPORT", "LATITUDE", "AIRPORT_ID", "AIRPORT_STATE_FIPS"]

    frame = airports.read_master(folder, subset)

    assert list(frame.columns) == subset
    assert frame["AIRPORT"].tolist() == ["01A", "ZZZ"]
    assert str(frame["AIRPORT_ID"].dtype) == "int64"
    assert str(frame["LATITUDE"].dtype) == "float64"
    assert frame["AIRPORT_STATE_FIPS"].iloc[0] == "02"


def test_read_without_columns_returns_all_in_header_order(tmp_path):
    folder = tmp_path / "airports"
    airports.download_master(folder, session=FakeSession())

    assert list(airports.read_master(folder).columns) == REAL_HEADER


def test_read_keeps_missing_coordinates_as_nulls_and_empty_text_as_empty(tmp_path):
    folder = tmp_path / "airports"
    airports.download_master(folder, session=FakeSession())

    frame = airports.read_master(folder)

    assert frame["LATITUDE"].isna().tolist() == [False, True]
    assert frame["LONGITUDE"].isna().tolist() == [False, True]
    assert frame["UTC_LOCAL_TIME_VARIATION"].tolist() == ["-0500", ""]
    assert frame["AIRPORT_THRU_DATE"].tolist() == ["", "6/30/2011 12:00:00 AM"]


def test_read_absent_master_names_the_download_command(tmp_path):
    with pytest.raises(
        ValueError, match=r"not in the manifest.*uv run airline-research ingest --only airports"
    ):
        airports.read_master(tmp_path)


def test_read_when_file_is_deleted_but_entry_remains_raises_file_error(tmp_path):
    folder = tmp_path / "airports"
    airports.download_master(folder, session=FakeSession())
    (folder / "master.parquet").unlink()

    with pytest.raises(FileNotFoundError):
        airports.read_master(folder)


def test_default_folder_is_raw_dir_airports(tmp_path, monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.airports.download.raw_dir", lambda: tmp_path)

    airports.download_master(session=FakeSession())

    assert (tmp_path / "airports" / "master.parquet").is_file()
