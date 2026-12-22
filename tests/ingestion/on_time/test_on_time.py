import io
import zipfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.ingestion import on_time
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.on_time.schema import ON_TIME_SCHEMA

EXPECTED_TYPES = {
    "YEAR": pa.int32(),
    "MONTH": pa.int32(),
    "MKT_UNIQUE_CARRIER": pa.string(),
    "OP_UNIQUE_CARRIER": pa.string(),
    "ORIGIN": pa.string(),
    "DEST": pa.string(),
    "DEP_DELAY_NEW": pa.float64(),
    "DEP_DEL15": pa.float64(),
    "ARR_DELAY_NEW": pa.float64(),
    "ARR_DEL15": pa.float64(),
    "CANCELLED": pa.float64(),
    "DIVERTED": pa.float64(),
}
REAL_HEADER = list(EXPECTED_TYPES)

FORM_PAGE = (
    '<form name="Form1">'
    '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="vs&amp;1" />'
    '<input type="hidden" name="__VIEWSTATEGENERATOR" id="__VIEWSTATEGENERATOR" value="gen" />'
    '<input type="hidden" name="__EVENTVALIDATION" id="__EVENTVALIDATION" value="ev" />'
    "</form>"
)


def make_zip(year: int, month: int) -> bytes:
    flown = f"{year},{month},AA,MQ,DFW,LAX,5.00,0.00,12.00,0.00,0.00,0.00"
    cancelled = f"{year},{month},UA,UA,ORD,SFO,,,,,1.00,0.00"
    csv = "\n".join([",".join(REAL_HEADER), flown, cancelled]) + "\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("T_ONTIME_MARKETING.csv", csv)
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
        data = kwargs["data"]
        return FakeResponse(body=make_zip(int(data["cboYear"]), int(data["cboPeriod"])))


def test_schema_pins_every_column_name_and_type():
    assert ON_TIME_SCHEMA.names == REAL_HEADER
    assert len(ON_TIME_SCHEMA) == 12
    assert {f.name: f.type for f in ON_TIME_SCHEMA} == EXPECTED_TYPES


def test_download_leaves_zero_padded_parquet_and_manifest_without_zip(tmp_path):
    folder = tmp_path / "on_time"
    fetched = on_time.download_on_time(
        folder, start="2021-03", end="2021-04", session=FakeSession()
    )

    assert fetched == ["2021-03", "2021-04"]
    assert set(read_manifest(folder)) == {"2021-03", "2021-04"}
    assert read_manifest(folder)["2021-03"].rows == 2
    leftovers = sorted(p.name for p in folder.rglob("*") if p.is_file())
    assert leftovers == ["2021-03.parquet", "2021-04.parquet", "manifest.json"]
    assert not [p for p in folder.iterdir() if p.is_dir()]
    assert pq.read_schema(folder / "2021-03.parquet").equals(ON_TIME_SCHEMA)


def test_form_flow_posts_state_year_unpadded_month_and_all_twelve_fields(tmp_path):
    session = FakeSession()
    on_time.download_on_time(tmp_path / "on_time", start="2021-03", end="2021-03", session=session)

    (post,) = session.posts
    data = post["data"]
    assert data["__VIEWSTATE"] == "vs&1"
    assert data["__VIEWSTATEGENERATOR"] == "gen"
    assert data["__EVENTVALIDATION"] == "ev"
    assert data["cboYear"] == "2021"
    assert data["cboPeriod"] == "3"
    assert data["cboGeography"] == "All"
    assert data["btnDownload"] == "Download"
    assert {name: data[name] for name in REAL_HEADER} == dict.fromkeys(REAL_HEADER, "on")
    assert post["headers"] == {"Referer": session.gets[0]["url"] + "?landing"}
    assert (
        post["params"]
        == session.gets[0]["params"]
        == {
            "QO_fu146_anzr": "b0-gvzr",
            "gnoyr_VQ": "FGK",
        }
    )


def test_second_call_fetches_nothing_for_recorded_months(tmp_path):
    folder = tmp_path / "on_time"
    on_time.download_on_time(folder, start="2021-01", end="2021-02", session=FakeSession())
    second = FakeSession()
    fetched = on_time.download_on_time(folder, start="2021-01", end="2021-03", session=second)

    assert fetched == ["2021-03"]
    assert [p["data"]["cboPeriod"] for p in second.posts] == ["3"]
    assert len(second.gets) == 1
    assert on_time.download_on_time(folder, start="2021-01", end="2021-03", session=second) == []
    assert len(second.posts) == 1


def test_failed_conversion_leaves_no_zip_or_record(tmp_path):
    folder = tmp_path / "on_time"

    class BadSession(FakeSession):
        def post(self, url, **kwargs):
            return FakeResponse(body=b"not a zip")

    with pytest.raises(Exception):  # noqa: B017
        on_time.download_on_time(folder, start="2021-03", end="2021-03", session=BadSession())

    assert read_manifest(folder) == {}
    assert not [p for p in folder.rglob("*") if p.is_file()]


def test_read_returns_only_requested_columns_in_schema_types(tmp_path):
    folder = tmp_path / "on_time"
    on_time.download_on_time(folder, start="2021-03", end="2021-04", session=FakeSession())
    subset = [
        "YEAR",
        "MONTH",
        "MKT_UNIQUE_CARRIER",
        "OP_UNIQUE_CARRIER",
        "ORIGIN",
        "DEST",
        "CANCELLED",
    ]

    frame = on_time.read_on_time(folder, ["2021-03", "2021-04"], subset)

    assert list(frame.columns) == subset
    assert len(frame) == 4
    assert sorted(frame["MONTH"].unique()) == [3, 4]
    assert str(frame["YEAR"].dtype) == "int32"
    assert str(frame["CANCELLED"].dtype) == "float64"
    assert sorted(frame["CANCELLED"].unique()) == [0.0, 1.0]


def test_read_keeps_nulls_of_cancelled_flights(tmp_path):
    folder = tmp_path / "on_time"
    on_time.download_on_time(folder, start="2021-03", end="2021-03", session=FakeSession())

    frame = on_time.read_on_time(folder, ["2021-03"], ["DEP_DELAY_NEW", "ARR_DEL15"])

    assert frame["DEP_DELAY_NEW"].isna().sum() == 1
    assert frame["ARR_DEL15"].isna().sum() == 1


def test_read_without_columns_returns_all(tmp_path):
    folder = tmp_path / "on_time"
    on_time.download_on_time(folder, start="2021-03", end="2021-03", session=FakeSession())

    assert list(on_time.read_on_time(folder, ["2021-03"]).columns) == REAL_HEADER


def test_read_names_period_missing_from_manifest(tmp_path):
    folder = tmp_path / "on_time"
    on_time.download_on_time(folder, start="2021-03", end="2021-03", session=FakeSession())

    with pytest.raises(ValueError, match="2021-07"):
        on_time.read_on_time(folder, ["2021-03", "2021-07"])


def test_default_folder_is_raw_dir_on_time(tmp_path, monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.on_time.download.raw_dir", lambda: tmp_path)

    on_time.download_on_time(start="2021-03", end="2021-03", session=FakeSession())

    assert (tmp_path / "on_time" / "2021-03.parquet").is_file()


def test_default_range_is_sixty_months(tmp_path):
    session = FakeSession()
    fetched = on_time.download_on_time(tmp_path / "on_time", session=session)

    assert len(fetched) == 60
    assert fetched[0] == "2021-01"
    assert fetched[-1] == "2025-12"


def test_read_no_periods_returns_empty_frame_with_requested_columns(tmp_path):
    frame = on_time.read_on_time(tmp_path, [], ["YEAR"])

    assert list(frame.columns) == ["YEAR"]
    assert frame.empty
