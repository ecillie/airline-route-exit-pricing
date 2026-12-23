import io
import zipfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.ingestion import p6
from airline_research.ingestion.common.form41 import FORM_URL
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.p6.schema import P6_SCHEMA

EXPECTED_TYPES = {
    "SALARIES_BENEFITS": pa.float64(),
    "UNIQUE_CARRIER": pa.string(),
    "UNIQUE_CARRIER_NAME": pa.string(),
    "UNIQUE_CARRIER_ENTITY": pa.string(),
    "REGION": pa.string(),
    "YEAR": pa.int32(),
    "QUARTER": pa.int32(),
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
        f",KLQ,Kalitta Charters II,16770,I,{year},1",
        f"1052.75,KLQ,Kalitta Charters II,06774,D,{year},3",
    ]
    csv = "\r\n".join([",".join(REAL_HEADER), *rows]) + "\r\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("T_F41SCHEDULE_P6.csv", csv)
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
    assert P6_SCHEMA.names == REAL_HEADER
    assert len(P6_SCHEMA) == 7
    assert {f.name: f.type for f in P6_SCHEMA} == EXPECTED_TYPES


def test_download_leaves_parquet_and_manifest_without_zip(tmp_path):
    folder = tmp_path / "p6"
    fetched = p6.download_p6(folder, start="2021", end="2022", session=FakeSession())

    assert fetched == ["2021", "2022"]
    assert set(read_manifest(folder)) == {"2021", "2022"}
    assert read_manifest(folder)["2021"].rows == 2
    leftovers = sorted(p.name for p in folder.rglob("*") if p.is_file())
    assert leftovers == ["2021.parquet", "2022.parquet", "manifest.json"]
    assert not [p for p in folder.iterdir() if p.is_dir()]
    assert pq.read_schema(folder / "2021.parquet").equals(P6_SCHEMA)


def test_form_flow_requests_the_p6_table_for_the_year(tmp_path):
    session = FakeSession()
    p6.download_p6(tmp_path / "p6", start="2022", end="2022", session=session)

    (post,) = session.posts
    data = post["data"]
    assert post["url"] == FORM_URL
    assert post["params"] == {"QO_fu146_anzr": "Nv4 Pn44vr4 Sv0n0pvny", "gnoyr_VQ": "FME"}
    assert data["__VIEWSTATE"] == "vs&1"
    assert data["cboYear"] == "2022"
    assert data["cboPeriod"] == "All"
    assert {name for name, value in data.items() if value == "on"} == set(REAL_HEADER)
    assert session.headers == {}


def test_default_range_is_2021_through_2025(tmp_path):
    session = FakeSession()

    fetched = p6.download_p6(tmp_path / "p6", session=session)

    assert fetched == ["2021", "2022", "2023", "2024", "2025"]
    assert [p["data"]["cboYear"] for p in session.posts] == fetched


def test_rerun_with_everything_recorded_makes_zero_requests(tmp_path):
    folder = tmp_path / "p6"
    p6.download_p6(folder, session=FakeSession())
    second = FakeSession()

    fetched = p6.download_p6(folder, session=second)

    assert fetched == []
    assert second.gets == []
    assert second.posts == []


def test_second_call_fetches_only_years_missing_from_the_manifest(tmp_path):
    folder = tmp_path / "p6"
    p6.download_p6(folder, start="2021", end="2022", session=FakeSession())
    second = FakeSession()

    fetched = p6.download_p6(folder, start="2021", end="2023", session=second)

    assert fetched == ["2023"]
    assert [p["data"]["cboYear"] for p in second.posts] == ["2023"]


def test_failed_conversion_leaves_no_zip_or_record(tmp_path):
    folder = tmp_path / "p6"

    class BadSession(FakeSession):
        def post(self, url, **kwargs):
            return FakeResponse(body=b"not a zip")

    with pytest.raises(RuntimeError, match="something other than a zip for p6 2021"):
        p6.download_p6(folder, start="2021", end="2021", session=BadSession())

    assert read_manifest(folder) == {}
    assert not [p for p in folder.rglob("*") if p.is_file()]


def test_read_returns_requested_columns_in_schema_types(tmp_path):
    folder = tmp_path / "p6"
    p6.download_p6(folder, start="2021", end="2022", session=FakeSession())

    frame = p6.read_p6(
        folder, ["2021", "2022"], ["YEAR", "SALARIES_BENEFITS", "UNIQUE_CARRIER_ENTITY", "REGION"]
    )

    assert list(frame.columns) == ["YEAR", "SALARIES_BENEFITS", "UNIQUE_CARRIER_ENTITY", "REGION"]
    assert len(frame) == 4
    assert sorted(frame["YEAR"].unique()) == [2021, 2022]
    assert str(frame["YEAR"].dtype) == "int32"
    assert str(frame["SALARIES_BENEFITS"].dtype) == "float64"
    assert frame["SALARIES_BENEFITS"].isna().sum() == 2
    assert sorted(frame["SALARIES_BENEFITS"].dropna()) == [1052.75, 1052.75]
    assert set(frame["UNIQUE_CARRIER_ENTITY"]) == {"16770", "06774"}
    assert set(frame["REGION"]) == {"I", "D"}
    assert all(isinstance(v, str) for v in frame["UNIQUE_CARRIER_ENTITY"])


def test_read_without_columns_returns_all(tmp_path):
    folder = tmp_path / "p6"
    p6.download_p6(folder, start="2021", end="2021", session=FakeSession())

    frame = p6.read_p6(folder, ["2021"])

    assert list(frame.columns) == REAL_HEADER
    assert str(frame["QUARTER"].dtype) == "int32"
    assert str(frame["SALARIES_BENEFITS"].dtype) == "float64"
    assert set(frame["UNIQUE_CARRIER"]) == {"KLQ"}
    assert set(frame["UNIQUE_CARRIER_NAME"]) == {"Kalitta Charters II"}


def test_read_names_period_missing_from_manifest(tmp_path):
    folder = tmp_path / "p6"
    p6.download_p6(folder, start="2021", end="2021", session=FakeSession())

    with pytest.raises(ValueError, match=r"Periods not in the manifest of .*: \['2024'\]"):
        p6.read_p6(folder, ["2021", "2024"])


def test_default_folder_is_raw_dir_p6(tmp_path, monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.p6.download.raw_dir", lambda: tmp_path)

    p6.download_p6(start="2021", end="2021", session=FakeSession())

    assert (tmp_path / "p6" / "2021.parquet").is_file()


def test_read_no_periods_returns_empty_frame_with_requested_columns(tmp_path):
    frame = p6.read_p6(tmp_path, [], ["YEAR"])

    assert list(frame.columns) == ["YEAR"]
    assert frame.empty
