import io
import zipfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.ingestion import p10
from airline_research.ingestion.common.form41 import FORM_URL
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.p10.schema import P10_SCHEMA

EXPECTED_TYPES = {
    "YEAR": pa.int32(),
    "UNIQUE_CARRIER": pa.string(),
    "UNIQUE_CARRIER_NAME": pa.string(),
    "ENTITY": pa.string(),
    "PILOTS_COPILOTS": pa.int64(),
    "OTHER_FLT_PERS": pa.int64(),
    "TOTAL": pa.int64(),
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
        f'{year},09Q,"Swift Air, LLC d/b/a Eastern",D,170,0,538',
        f"{year},1BQ,Eastern Airlines,I,,33,212",
    ]
    csv = "\r\n".join([",".join(REAL_HEADER), *rows]) + "\r\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("T_F41SCHEDULE_P10.csv", csv)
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

    def get(self, url, **kwargs):
        self.gets.append({"url": url, **kwargs})
        return FakeResponse(text=FORM_PAGE, url=url + "?landing")

    def post(self, url, **kwargs):
        assert kwargs.get("stream") is True
        self.posts.append({"url": url, **kwargs})
        return FakeResponse(body=make_zip(int(kwargs["data"]["cboYear"])))


def test_schema_pins_every_column_name_and_type():
    assert P10_SCHEMA.names == REAL_HEADER
    assert len(P10_SCHEMA) == 7
    assert {f.name: f.type for f in P10_SCHEMA} == EXPECTED_TYPES


def test_download_leaves_parquet_and_manifest_without_zip(tmp_path):
    folder = tmp_path / "p10"
    fetched = p10.download_p10(folder, start="2021", end="2022", session=FakeSession())

    assert fetched == ["2021", "2022"]
    assert set(read_manifest(folder)) == {"2021", "2022"}
    assert read_manifest(folder)["2021"].rows == 2
    leftovers = sorted(p.name for p in folder.rglob("*") if p.is_file())
    assert leftovers == ["2021.parquet", "2022.parquet", "manifest.json"]
    assert not [p for p in folder.iterdir() if p.is_dir()]
    assert pq.read_schema(folder / "2021.parquet").equals(P10_SCHEMA)


def test_form_flow_requests_the_p10_table_for_the_year(tmp_path):
    session = FakeSession()
    p10.download_p10(tmp_path / "p10", start="2022", end="2022", session=session)

    (post,) = session.posts
    data = post["data"]
    assert post["url"] == FORM_URL
    assert post["params"] == {"QO_fu146_anzr": "Nv4 Pn44vr4 Sv0n0pvny", "gnoyr_VQ": "GDF"}
    assert data["__VIEWSTATE"] == "vs&1"
    assert data["cboYear"] == "2022"
    assert data["cboPeriod"] == "All"
    assert {name for name, value in data.items() if value == "on"} == set(REAL_HEADER)


def test_requests_carry_no_headers_beyond_the_referer(tmp_path):
    session = FakeSession()
    p10.download_p10(tmp_path / "p10", start="2022", end="2022", session=session)

    assert session.headers == {}
    (get,) = session.gets
    assert "headers" not in get
    assert "cookies" not in get
    (post,) = session.posts
    assert post["headers"] == {"Referer": FORM_URL + "?landing"}
    assert "cookies" not in post


def test_default_range_is_2021_through_2025(tmp_path):
    session = FakeSession()

    fetched = p10.download_p10(tmp_path / "p10", session=session)

    assert fetched == ["2021", "2022", "2023", "2024", "2025"]
    assert [p["data"]["cboYear"] for p in session.posts] == fetched


def test_rerun_with_everything_recorded_makes_zero_requests(tmp_path):
    folder = tmp_path / "p10"
    p10.download_p10(folder, session=FakeSession())
    second = FakeSession()

    fetched = p10.download_p10(folder, session=second)

    assert fetched == []
    assert second.gets == []
    assert second.posts == []


def test_second_call_fetches_only_years_missing_from_the_manifest(tmp_path):
    folder = tmp_path / "p10"
    p10.download_p10(folder, start="2021", end="2022", session=FakeSession())
    second = FakeSession()

    fetched = p10.download_p10(folder, start="2021", end="2023", session=second)

    assert fetched == ["2023"]
    assert [p["data"]["cboYear"] for p in second.posts] == ["2023"]


def test_failed_conversion_leaves_no_zip_or_record(tmp_path):
    folder = tmp_path / "p10"

    class BadSession(FakeSession):
        def post(self, url, **kwargs):
            return FakeResponse(body=b"not a zip")

    with pytest.raises(RuntimeError, match="something other than a zip for p10 2021"):
        p10.download_p10(folder, start="2021", end="2021", session=BadSession())

    assert read_manifest(folder) == {}
    assert not [p for p in folder.rglob("*") if p.is_file()]


def test_read_returns_every_requested_column_in_schema_types(tmp_path):
    folder = tmp_path / "p10"
    p10.download_p10(folder, start="2021", end="2022", session=FakeSession())
    requested = ["TOTAL", "ENTITY", "YEAR", "UNIQUE_CARRIER_NAME", "OTHER_FLT_PERS"]
    requested += ["UNIQUE_CARRIER", "PILOTS_COPILOTS"]

    frame = p10.read_p10(folder, ["2021", "2022"], requested)

    assert list(frame.columns) == requested
    assert len(frame) == 4
    # Every requested column keeps its schema type in the stored file.
    stored = pq.read_table(folder / "2021.parquet", columns=requested).schema
    assert {f.name: f.type for f in stored} == {name: EXPECTED_TYPES[name] for name in requested}
    # PILOTS_COPILOTS has an empty cell, so pandas widens its int64 to float64 with NaN.
    assert {name: str(dtype) for name, dtype in frame.dtypes.items() if name != "ENTITY"} == {
        "TOTAL": "int64",
        "YEAR": "int32",
        "UNIQUE_CARRIER_NAME": "object",
        "OTHER_FLT_PERS": "int64",
        "UNIQUE_CARRIER": "object",
        "PILOTS_COPILOTS": "float64",
    }
    assert sorted(frame["YEAR"].unique()) == [2021, 2022]
    assert list(frame["TOTAL"]) == [538, 212, 538, 212]
    assert list(frame["OTHER_FLT_PERS"]) == [0, 33, 0, 33]
    assert frame["PILOTS_COPILOTS"].isna().sum() == 2
    assert sorted(frame["PILOTS_COPILOTS"].dropna()) == [170.0, 170.0]
    assert set(frame["UNIQUE_CARRIER"]) == {"09Q", "1BQ"}
    assert set(frame["ENTITY"]) == {"D", "I"}
    assert all(isinstance(v, str) for v in frame["UNIQUE_CARRIER"])
    assert set(frame["UNIQUE_CARRIER_NAME"]) == {"Swift Air, LLC d/b/a Eastern", "Eastern Airlines"}


def test_read_without_columns_returns_all_in_schema_order(tmp_path):
    folder = tmp_path / "p10"
    p10.download_p10(folder, start="2021", end="2021", session=FakeSession())

    frame = p10.read_p10(folder, ["2021"])

    assert list(frame.columns) == REAL_HEADER
    assert len(frame) == 2


def test_read_a_subset_returns_only_those_columns(tmp_path):
    folder = tmp_path / "p10"
    p10.download_p10(folder, start="2021", end="2021", session=FakeSession())

    frame = p10.read_p10(folder, ["2021"], ["YEAR", "TOTAL"])

    assert list(frame.columns) == ["YEAR", "TOTAL"]


def test_read_names_period_missing_from_manifest(tmp_path):
    folder = tmp_path / "p10"
    p10.download_p10(folder, start="2021", end="2021", session=FakeSession())

    with pytest.raises(ValueError, match=r"Periods not in the manifest of .*: \['2024'\]"):
        p10.read_p10(folder, ["2021", "2024"])


def test_default_folder_is_raw_dir_p10(tmp_path, monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.p10.download.raw_dir", lambda: tmp_path)

    p10.download_p10(start="2021", end="2021", session=FakeSession())

    assert (tmp_path / "p10" / "2021.parquet").is_file()


def test_read_no_periods_returns_empty_frame_with_requested_columns(tmp_path):
    frame = p10.read_p10(tmp_path, [], ["YEAR"])

    assert list(frame.columns) == ["YEAR"]
    assert frame.empty
