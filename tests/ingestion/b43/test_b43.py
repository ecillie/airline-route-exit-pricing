import io
import zipfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.ingestion import b43
from airline_research.ingestion.b43.schema import B43_SCHEMA
from airline_research.ingestion.common.form41 import FORM_URL
from airline_research.ingestion.common.manifest import read_manifest

EXPECTED_TYPES = {
    "YEAR": pa.int32(),
    "UNIQUE_CARRIER_NAME": pa.string(),
    "TAIL_NUMBER": pa.string(),
    "AIRCRAFT_STATUS": pa.string(),
    "OPERATING_STATUS": pa.string(),
    "MANUFACTURER": pa.string(),
    "AIRCRAFT_TYPE": pa.string(),
    "MODEL": pa.string(),
    "UNIQUE_CARRIER": pa.string(),
}
REAL_HEADER = list(EXPECTED_TYPES)

FORM_PAGE = (
    '<form name="Form1">'
    '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="vs&amp;1" />'
    '<input type="hidden" name="__VIEWSTATEGENERATOR" id="__VIEWSTATEGENERATOR" value="gen" />'
    '<input type="hidden" name="__EVENTVALIDATION" id="__EVENTVALIDATION" value="ev" />'
    "</form>"
)


def make_zip(year: int) -> bytes:
    rows = [
        f'{year},"Swift Air, LLC d/b/a Eastern",N430CJ,b,Y,BOEING,0351,B767-328,09Q',
        f"{year},Eastern Airlines,N652GT,o,N,AIRBUS,6252,,1BQ",
    ]
    csv = "\r\n".join([",".join(REAL_HEADER), *rows]) + "\r\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("T_F41SCHEDULE_B43.csv", csv)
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
        self.headers: dict = {}
        self.cookies: dict = {}

    def get(self, url, **kwargs):
        self.gets.append({"url": url, **kwargs})
        return FakeResponse(text=FORM_PAGE, url=url + "?landing")

    def post(self, url, **kwargs):
        assert kwargs.get("stream") is True
        self.posts.append({"url": url, **kwargs})
        return FakeResponse(body=make_zip(int(kwargs["data"]["cboYear"])))


def test_schema_pins_every_column_name_and_type():
    assert B43_SCHEMA.names == REAL_HEADER
    assert len(B43_SCHEMA) == 9
    assert {f.name: f.type for f in B43_SCHEMA} == EXPECTED_TYPES


def test_download_leaves_parquet_and_manifest_without_zip(tmp_path):
    folder = tmp_path / "b43"
    fetched = b43.download_b43(folder, start="2021", end="2022", session=FakeSession())

    assert fetched == ["2021", "2022"]
    assert set(read_manifest(folder)) == {"2021", "2022"}
    assert read_manifest(folder)["2021"].rows == 2
    leftovers = sorted(p.name for p in folder.rglob("*") if p.is_file())
    assert leftovers == ["2021.parquet", "2022.parquet", "manifest.json"]
    assert not [p for p in folder.iterdir() if p.is_dir()]
    assert pq.read_schema(folder / "2021.parquet").equals(B43_SCHEMA)


def test_form_flow_requests_the_b43_table_for_the_year(tmp_path):
    session = FakeSession()
    b43.download_b43(tmp_path / "b43", start="2022", end="2022", session=session)

    (post,) = session.posts
    data = post["data"]
    assert post["url"] == FORM_URL
    assert post["params"] == {"QO_fu146_anzr": "Nv4 Pn44vr4 Sv0n0pvny", "gnoyr_VQ": "GEH"}
    assert data["__VIEWSTATE"] == "vs&1"
    assert data["cboYear"] == "2022"
    assert data["cboPeriod"] == "All"
    assert {name for name, value in data.items() if value == "on"} == set(REAL_HEADER)


def test_requests_carry_no_headers_beyond_the_referer(tmp_path):
    session = FakeSession()
    b43.download_b43(tmp_path / "b43", start="2022", end="2022", session=session)

    assert session.headers == {}
    assert session.cookies == {}
    (get,) = session.gets
    assert "headers" not in get
    assert "cookies" not in get
    (post,) = session.posts
    assert post["headers"] == {"Referer": FORM_URL + "?landing"}
    assert "cookies" not in post


def test_default_session_is_a_plain_requests_session_with_no_headers(tmp_path, monkeypatch):
    created: list[FakeSession] = []

    def factory():
        created.append(FakeSession())
        return created[-1]

    monkeypatch.setattr("airline_research.ingestion.b43.download.requests.Session", factory)

    b43.download_b43(tmp_path / "b43", start="2022", end="2022")

    (session,) = created
    assert session.headers == {}
    assert session.cookies == {}
    assert len(session.gets) == 1
    assert len(session.posts) == 1
    assert "headers" not in session.gets[0]
    assert "cookies" not in session.gets[0]
    assert session.posts[0]["headers"] == {"Referer": FORM_URL + "?landing"}
    assert "cookies" not in session.posts[0]


def test_default_range_is_2021_through_2025(tmp_path):
    session = FakeSession()

    fetched = b43.download_b43(tmp_path / "b43", session=session)

    assert fetched == ["2021", "2022", "2023", "2024", "2025"]
    assert [p["data"]["cboYear"] for p in session.posts] == fetched


def test_rerun_with_everything_recorded_makes_zero_requests(tmp_path):
    folder = tmp_path / "b43"
    b43.download_b43(folder, session=FakeSession())
    second = FakeSession()

    fetched = b43.download_b43(folder, session=second)

    assert fetched == []
    assert second.gets == []
    assert second.posts == []


def test_second_call_fetches_only_years_missing_from_the_manifest(tmp_path):
    folder = tmp_path / "b43"
    b43.download_b43(folder, start="2021", end="2022", session=FakeSession())
    second = FakeSession()

    fetched = b43.download_b43(folder, start="2021", end="2023", session=second)

    assert fetched == ["2023"]
    assert [p["data"]["cboYear"] for p in second.posts] == ["2023"]


def test_failed_conversion_leaves_no_zip_or_record(tmp_path):
    folder = tmp_path / "b43"

    class BadSession(FakeSession):
        def post(self, url, **kwargs):
            return FakeResponse(body=b"not a zip")

    with pytest.raises(RuntimeError, match="something other than a zip for b43 2021"):
        b43.download_b43(folder, start="2021", end="2021", session=BadSession())

    assert read_manifest(folder) == {}
    assert not [p for p in folder.rglob("*") if p.is_file()]


def test_a_changed_header_is_refused_and_nothing_is_recorded(tmp_path):
    folder = tmp_path / "b43"

    class NoModelSession(FakeSession):
        def post(self, url, **kwargs):
            header = [name for name in REAL_HEADER if name != "MODEL"]
            row = "2021,Eastern Airlines,N652GT,o,N,AIRBUS,6252,1BQ"
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                archive.writestr("T_F41SCHEDULE_B43.csv", ",".join(header) + "\r\n" + row + "\r\n")
            return FakeResponse(body=buffer.getvalue())

    with pytest.raises(
        ValueError,
        match=r"CSV columns differ from schema in .*: unexpected \[\], missing \['MODEL'\]",
    ):
        b43.download_b43(folder, start="2021", end="2021", session=NoModelSession())

    assert read_manifest(folder) == {}
    assert not [p for p in folder.rglob("*") if p.is_file()]


def test_read_returns_every_requested_column_in_schema_types(tmp_path):
    folder = tmp_path / "b43"
    b43.download_b43(folder, start="2021", end="2022", session=FakeSession())
    requested = ["MODEL", "UNIQUE_CARRIER", "AIRCRAFT_TYPE", "YEAR", "TAIL_NUMBER"]
    requested += ["OPERATING_STATUS", "UNIQUE_CARRIER_NAME", "MANUFACTURER", "AIRCRAFT_STATUS"]

    frame = b43.read_b43(folder, ["2021", "2022"], requested)

    assert list(frame.columns) == requested
    assert len(frame) == 4
    # Every requested column keeps its schema type in the stored file.
    stored = pq.read_table(folder / "2021.parquet", columns=requested).schema
    assert {f.name: f.type for f in stored} == {name: EXPECTED_TYPES[name] for name in requested}
    assert frame["YEAR"].dtype == "int32"
    assert sorted(frame["YEAR"].unique()) == [2021, 2022]
    # AIRCRAFT_TYPE keeps its leading zero, so it must stay a string.
    assert sorted(set(frame["AIRCRAFT_TYPE"])) == ["0351", "6252"]
    assert all(isinstance(v, str) for v in frame["AIRCRAFT_TYPE"])
    assert set(frame["UNIQUE_CARRIER"]) == {"09Q", "1BQ"}
    assert set(frame["UNIQUE_CARRIER_NAME"]) == {"Swift Air, LLC d/b/a Eastern", "Eastern Airlines"}
    assert set(frame["TAIL_NUMBER"]) == {"N430CJ", "N652GT"}
    assert set(frame["AIRCRAFT_STATUS"]) == {"b", "o"}
    assert set(frame["OPERATING_STATUS"]) == {"Y", "N"}
    assert set(frame["MANUFACTURER"]) == {"BOEING", "AIRBUS"}
    # The shared converter keeps an empty text cell as an empty string, not a null.
    assert list(frame["MODEL"]) == ["B767-328", "", "B767-328", ""]


def test_read_without_columns_returns_all_in_schema_order(tmp_path):
    folder = tmp_path / "b43"
    b43.download_b43(folder, start="2021", end="2021", session=FakeSession())

    frame = b43.read_b43(folder, ["2021"])

    assert list(frame.columns) == REAL_HEADER
    assert len(frame) == 2


def test_read_a_subset_returns_only_those_columns(tmp_path):
    folder = tmp_path / "b43"
    b43.download_b43(folder, start="2021", end="2021", session=FakeSession())

    frame = b43.read_b43(folder, ["2021"], ["YEAR", "MODEL"])

    assert list(frame.columns) == ["YEAR", "MODEL"]


def test_read_names_period_missing_from_manifest(tmp_path):
    folder = tmp_path / "b43"
    b43.download_b43(folder, start="2021", end="2021", session=FakeSession())

    with pytest.raises(ValueError, match=r"Periods not in the manifest of .*: \['2024'\]"):
        b43.read_b43(folder, ["2021", "2024"])


def test_default_folder_is_raw_dir_b43(tmp_path, monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.b43.download.raw_dir", lambda: tmp_path)

    b43.download_b43(start="2021", end="2021", session=FakeSession())

    assert (tmp_path / "b43" / "2021.parquet").is_file()


def test_read_no_periods_returns_empty_frame_with_requested_columns(tmp_path):
    frame = b43.read_b43(tmp_path, [], ["YEAR"])

    assert list(frame.columns) == ["YEAR"]
    assert frame.empty
