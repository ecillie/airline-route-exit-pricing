import io
import zipfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import requests

from airline_research.ingestion import t100_mark
from airline_research.ingestion.common.manifest import read_manifest

# Header order as BTS served it for 2023 (T_T100D_MARKET_US_CARRIER_ONLY.csv).
REAL_HEADER = (
    "PASSENGERS,FREIGHT,MAIL,DISTANCE,UNIQUE_CARRIER,AIRLINE_ID,UNIQUE_CARRIER_NAME,"
    "UNIQUE_CARRIER_ENTITY,REGION,CARRIER,CARRIER_NAME,CARRIER_GROUP,CARRIER_GROUP_NEW,"
    "ORIGIN_AIRPORT_ID,ORIGIN_AIRPORT_SEQ_ID,ORIGIN_CITY_MARKET_ID,ORIGIN,ORIGIN_CITY_NAME,"
    "ORIGIN_STATE_ABR,ORIGIN_STATE_FIPS,ORIGIN_STATE_NM,ORIGIN_WAC,DEST_AIRPORT_ID,"
    "DEST_AIRPORT_SEQ_ID,DEST_CITY_MARKET_ID,DEST,DEST_CITY_NAME,DEST_STATE_ABR,"
    "DEST_STATE_FIPS,DEST_STATE_NM,DEST_WAC,YEAR,QUARTER,MONTH,DISTANCE_GROUP,CLASS"
).split(",")

FORM_PAGE = (
    '<form name="Form1">'
    '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="vs&amp;1" />'
    '<input type="hidden" name="__VIEWSTATEGENERATOR" id="__VIEWSTATEGENERATOR" value="gen" />'
    '<input type="hidden" name="__EVENTVALIDATION" id="__EVENTVALIDATION" value="ev" />'
    "</form>"
)


def make_zip(year: int) -> bytes:
    def row(passengers: str) -> str:
        return (
            f"{passengers},0.00,0.00,1000.00,"
            '3FQ,21979,"Western Air Charter, Inc.",01235,D,3FQ,"Western Air Charter, Inc.",2,2,'
            '10135,1013506,30135,ABE,"Allentown/Bethlehem/Easton, PA",PA,42,Pennsylvania,23,'
            '12892,1289208,32575,LAX,"Los Angeles, CA",CA,06,California,91,'
            f"{year},1,2,1,L"
        )

    text = "\r\n".join([",".join(REAL_HEADER), row("10.00"), row("")]) + "\r\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("T_T100D_MARKET_US_CARRIER_ONLY.csv", text)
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
        yield self.body


class FakeSession:
    def __init__(self):
        self.gets: list[dict] = []
        self.posts: list[dict] = []

    def get(self, url, **kwargs):
        self.gets.append({"url": url, **kwargs})
        return FakeResponse(text=FORM_PAGE, url=url + "?landing")

    def post(self, url, **kwargs):
        self.posts.append({"url": url, **kwargs})
        return FakeResponse(body=make_zip(int(kwargs["data"]["cboYear"])))

    @property
    def years(self) -> list[str]:
        return [post["data"]["cboYear"] for post in self.posts]


def test_download_saves_one_typed_parquet_per_default_year(tmp_path):
    folder = tmp_path / "t100_mark"

    fetched = t100_mark.download_t100_mark(folder, session=FakeSession())

    assert fetched == ["2021", "2022", "2023"]
    assert sorted(p.name for p in folder.iterdir()) == [
        "2021.parquet",
        "2022.parquet",
        "2023.parquet",
        "manifest.json",
    ]
    schema = pq.read_schema(folder / "2023.parquet")
    assert schema.names == REAL_HEADER
    assert schema.field("PASSENGERS").type == pa.float64()
    assert schema.field("ORIGIN_STATE_FIPS").type == pa.string()
    assert schema.field("ORIGIN_AIRPORT_ID").type == pa.int64()
    assert schema.field("MONTH").type == pa.int32()


def test_download_requests_the_market_form_for_the_year(tmp_path):
    session = FakeSession()

    t100_mark.download_t100_mark(tmp_path, start="2022", end="2022", session=session)

    (get,), (post,) = session.gets, session.posts
    assert get["params"]["gnoyr_VQ"] == "FIL"
    assert post["params"] == get["params"]
    assert post["headers"] == {"Referer": get["url"] + "?landing"}
    assert post["data"]["__VIEWSTATE"] == "vs&1"
    assert post["data"]["cboPeriod"] == "All"
    assert post["data"]["chkAllVars"] == "on"


def test_download_skips_years_already_saved(tmp_path):
    t100_mark.download_t100_mark(tmp_path, start="2021", end="2022", session=FakeSession())
    session = FakeSession()

    fetched = t100_mark.download_t100_mark(tmp_path, start="2021", end="2023", session=session)

    assert fetched == session.years == ["2023"]


def web_page(_year: int):
    yield b"<html>Request Rejected</html>"


def truncated_zip(year: int):
    yield make_zip(year)[:-30]


def broken_stream(year: int):
    yield make_zip(year)[:100]
    raise requests.ConnectionError("connection reset")


@pytest.mark.parametrize("chunks", [web_page, truncated_zip, broken_stream])
def test_bad_download_is_not_recorded_and_is_fetched_again(tmp_path, chunks):
    class BadResponse(FakeResponse):
        def iter_content(self, size):
            return chunks(2022)

    class FailsSecondYear(FakeSession):
        def post(self, url, **kwargs):
            good = super().post(url, **kwargs)
            return BadResponse() if kwargs["data"]["cboYear"] == "2022" else good

    with pytest.raises((zipfile.BadZipFile, requests.ConnectionError)):
        t100_mark.download_t100_mark(tmp_path, session=FailsSecondYear())

    assert set(read_manifest(tmp_path)) == {"2021"}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["2021.parquet", "manifest.json"]
    retry = FakeSession()
    t100_mark.download_t100_mark(tmp_path, session=retry)
    assert retry.years == ["2022", "2023"]


def test_default_folder_is_raw_dir_t100_mark(tmp_path, monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.t100_mark.download.raw_dir", lambda: tmp_path)

    t100_mark.download_t100_mark(start="2021", end="2021", session=FakeSession())

    assert (tmp_path / "t100_mark" / "2021.parquet").is_file()


def test_read_returns_requested_years_and_columns(tmp_path):
    t100_mark.download_t100_mark(tmp_path, session=FakeSession())

    frame = t100_mark.read_t100_mark(tmp_path, ["2021", "2023"], ["YEAR", "PASSENGERS"])

    assert list(frame.columns) == ["YEAR", "PASSENGERS"]
    assert frame["YEAR"].tolist() == [2021, 2021, 2023, 2023]
    assert frame["PASSENGERS"].isna().tolist() == [False, True, False, True]
    assert list(t100_mark.read_t100_mark(tmp_path, ["2022"]).columns) == REAL_HEADER


def test_read_names_a_year_that_was_never_saved(tmp_path):
    t100_mark.download_t100_mark(tmp_path, start="2021", end="2021", session=FakeSession())

    with pytest.raises(ValueError, match="2024"):
        t100_mark.read_t100_mark(tmp_path, ["2021", "2024"])


def test_read_of_no_years_is_empty_with_the_requested_columns(tmp_path):
    frame = t100_mark.read_t100_mark(tmp_path, [], ["YEAR"])

    assert list(frame.columns) == ["YEAR"]
    assert frame.empty
