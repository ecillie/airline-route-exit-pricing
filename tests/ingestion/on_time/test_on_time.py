import io
import re
import zipfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import requests

from airline_research.ingestion import on_time
from airline_research.ingestion.common.manifest import read_manifest, record_period
from airline_research.ingestion.on_time.schema import MARKETING_SCHEMA, ON_TIME_SCHEMA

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
BASE = "https://www.transtats.bts.gov/PREZIP/On_Time_Marketing_Carrier_On_Time_Performance_"


def url_of(period: str) -> str:
    year, month = period.split("-")
    return f"{BASE}Beginning_January_2018_{year}_{int(month)}.zip"


def make_zip(year: int, month: int) -> bytes:
    """Two rows under the real header: a padded name and a trailing comma on every line."""
    names = [
        "Operating_Airline " if name == "Operating_Airline" else name
        for name in MARKETING_SCHEMA.names
    ]
    rows = [
        {"Year": year, "Month": month, "Operating_Airline": "MQ", "DepDelay": "5.00"},
        {"Year": year, "Month": month, "Operating_Airline": "UA", "Cancelled": "1.00"},
    ]
    lines = [",".join(names) + ","]
    lines += [
        ",".join(str(row.get(name, "")) for name in MARKETING_SCHEMA.names) + "," for row in rows
    ]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("On_Time.csv", "\n".join(lines) + "\n")
        archive.writestr("readme.html", "<html></html>")
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, status_code: int, body: bytes):
        self.status_code = status_code
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error")

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            yield self.body[i : i + size]


class FakeSession:
    """BTS with every month up to ``latest``; ``answers`` overrides a month's (status, body)."""

    def __init__(
        self, latest: str = "2021-12", answers: dict[str, tuple[int, bytes]] | None = None
    ):
        self.latest = latest
        self.answers = answers or {}
        self.urls: list[str] = []
        self.asked: list[str] = []

    def get(self, url, *, stream, timeout):
        assert stream is True
        year, month = map(int, re.search(r"_(\d{4})_(\d+)\.zip$", url).groups())
        period = f"{year}-{month:02d}"
        self.urls.append(url)
        self.asked.append(period)
        if period in self.answers:
            return FakeResponse(*self.answers[period])
        if period > self.latest:
            return FakeResponse(404, b"<html>Not found</html>")
        return FakeResponse(200, make_zip(year, month))


@pytest.fixture(autouse=True)
def today(monkeypatch):
    """Fix the current month; a test may set another."""

    def set_month(period: str) -> None:
        monkeypatch.setattr(
            "airline_research.ingestion.on_time.download._this_month", lambda: period
        )

    set_month("2021-08")
    return set_month


def saved(folder):
    return sorted(p.name for p in folder.rglob("*") if p.is_file())


def test_read_schema_pins_every_column_name_and_type():
    assert ON_TIME_SCHEMA.names == list(EXPECTED_TYPES)
    assert {f.name: f.type for f in ON_TIME_SCHEMA} == EXPECTED_TYPES


def test_a_month_is_saved_with_all_columns_and_the_zip_url(tmp_path):
    folder = tmp_path / "on_time"

    fetched = on_time.download_on_time(
        folder, start="2021-03", end="2021-03", session=FakeSession()
    )

    assert fetched == ["2021-03"]
    assert saved(folder) == ["2021-03.parquet", "manifest.json"]
    assert not [p for p in folder.iterdir() if p.is_dir()]
    table = pq.read_table(folder / "2021-03.parquet")
    assert table.schema.equals(MARKETING_SCHEMA)
    assert table.num_columns == 119
    assert table["Operating_Airline"].to_pylist() == ["MQ", "UA"]
    record = read_manifest(folder)["2021-03"]
    assert (record.rows, record.url) == (2, url_of("2021-03"))


def test_december_2023_uses_the_parenthesised_name(tmp_path, today):
    today("2024-02")
    session = FakeSession(latest="2024-01")

    on_time.download_on_time(tmp_path, start="2023-11", end="2024-01", session=session)

    december = f"{BASE}(Beginning_January_2018)_2023_12.zip"
    assert read_manifest(tmp_path)["2023-12"].url == december
    assert set(session.urls) == {url_of("2023-11"), december, url_of("2024-01")}


def test_without_an_end_the_range_stops_at_the_newest_published_month(tmp_path):
    session = FakeSession(latest="2021-04")

    fetched = on_time.download_on_time(tmp_path, session=session)

    assert fetched == ["2021-01", "2021-02", "2021-03", "2021-04"]
    assert session.asked[:5] == ["2021-08", "2021-07", "2021-06", "2021-05", "2021-04"]


def test_a_later_run_fetches_only_the_newly_published_month(tmp_path):
    on_time.download_on_time(tmp_path, session=FakeSession(latest="2021-03"))
    session = FakeSession(latest="2021-04")

    assert on_time.download_on_time(tmp_path, session=session) == ["2021-04"]
    assert set(session.asked) == {"2021-04", "2021-05", "2021-06", "2021-07", "2021-08"}


def test_recorded_months_are_not_asked_for_again(tmp_path):
    on_time.download_on_time(tmp_path, start="2021-01", end="2021-03", session=FakeSession())
    session = FakeSession()

    assert on_time.download_on_time(tmp_path, end="2021-03", session=session) == []
    assert session.asked == []


@pytest.mark.parametrize("end", ["2021-12", "2025-12"])
def test_an_end_after_the_newest_published_month_is_cut_short(end, tmp_path):
    fetched = on_time.download_on_time(
        tmp_path, start="2021-03", end=end, session=FakeSession(latest="2021-04")
    )

    assert fetched == ["2021-03", "2021-04"]


def test_an_unpublished_month_asked_for_alone_saves_nothing(tmp_path):
    folder = tmp_path / "on_time"
    session = FakeSession(latest="2021-04")

    assert on_time.download_on_time(folder, start="2021-06", end="2021-06", session=session) == []
    assert not folder.exists()


@pytest.mark.parametrize(
    "answer",
    [(403, b"Forbidden"), (500, b"error"), (200, b"<html>Unavailable</html>"), (200, b"")],
    ids=["refused", "server-error", "web-page", "empty"],
)
@pytest.mark.parametrize("month", ["2021-02", "2021-08"], ids=["downloading", "searching"])
def test_an_answer_that_is_not_a_zip_stops_the_run(answer, month, tmp_path):
    session = FakeSession(latest="2021-03", answers={month: answer})

    with pytest.raises((requests.HTTPError, RuntimeError), match=r"403|500|without a zip"):
        on_time.download_on_time(tmp_path, session=session)

    assert session.asked[-1] == month
    assert set(read_manifest(tmp_path)) == ({"2021-01"} if month == "2021-02" else set())


def test_a_404_for_a_month_before_a_published_one_stops_the_run(tmp_path):
    session = FakeSession(latest="2021-04", answers={"2021-02": (404, b"")})

    with pytest.raises(RuntimeError, match="2021-02"):
        on_time.download_on_time(tmp_path, session=session)

    assert set(read_manifest(tmp_path)) == {"2021-01"}


def test_a_404_for_an_already_recorded_month_stops_the_run(tmp_path):
    on_time.download_on_time(tmp_path, start="2021-01", end="2021-02", session=FakeSession())
    (tmp_path / "2021-01.parquet").unlink()
    session = FakeSession(answers={"2021-01": (404, b"")})

    with pytest.raises(RuntimeError, match="2021-01"):
        on_time.download_on_time(tmp_path, start="2021-01", end="2021-01", session=session)


def test_a_year_of_404s_is_an_error_not_an_empty_range(tmp_path, today):
    today("2022-06")
    session = FakeSession(latest="2020-12")

    with pytest.raises(RuntimeError, match="12 months in a row"):
        on_time.download_on_time(tmp_path, session=session)

    assert len(session.asked) == 12


def test_a_truncated_zip_leaves_no_zip_or_record(tmp_path):
    folder = tmp_path / "on_time"
    session = FakeSession(answers={"2021-03": (200, make_zip(2021, 3)[:100])})

    with pytest.raises(zipfile.BadZipFile):
        on_time.download_on_time(folder, start="2021-03", end="2021-03", session=session)

    assert read_manifest(folder) == {}
    assert saved(folder) == []


def test_default_folder_is_raw_dir_on_time(tmp_path, monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.on_time.download.raw_dir", lambda: tmp_path)

    on_time.download_on_time(start="2021-03", end="2021-03", session=FakeSession())

    assert (tmp_path / "on_time" / "2021-03.parquet").is_file()


def write_months(folder, periods):
    """Record a flown and a cancelled flight per month in the columns the reader returns."""
    folder.mkdir(parents=True, exist_ok=True)
    for period in periods:
        year, month = map(int, period.split("-"))
        rows = [
            {"YEAR": year, "MONTH": month, "DEP_DELAY_NEW": 5.0, "CANCELLED": 0.0, "ARR_DEL15": 0},
            {"YEAR": year, "MONTH": month, "CANCELLED": 1.0},
        ]
        staged = folder / f".{period}.stage"
        pq.write_table(pa.Table.from_pylist(rows, schema=ON_TIME_SCHEMA), staged)
        record_period(folder, period, staged, rows=2, url="synthetic", downloaded_at="2024-01-01")
    return folder


def test_read_returns_only_requested_columns_in_schema_types(tmp_path):
    write_months(tmp_path, ["2021-03", "2021-04"])
    subset = ["YEAR", "MONTH", "CANCELLED"]

    frame = on_time.read_on_time(tmp_path, ["2021-03", "2021-04"], subset)

    assert list(frame.columns) == subset
    assert len(frame) == 4
    assert sorted(frame["MONTH"].unique()) == [3, 4]
    assert str(frame["YEAR"].dtype) == "int32"
    assert sorted(frame["CANCELLED"].unique()) == [0.0, 1.0]


def test_read_keeps_nulls_of_cancelled_flights(tmp_path):
    write_months(tmp_path, ["2021-03"])

    frame = on_time.read_on_time(tmp_path, ["2021-03"], ["DEP_DELAY_NEW", "ARR_DEL15"])

    assert frame["DEP_DELAY_NEW"].isna().sum() == 1
    assert frame["ARR_DEL15"].isna().sum() == 1


def test_read_without_columns_returns_all(tmp_path):
    write_months(tmp_path, ["2021-03"])

    assert list(on_time.read_on_time(tmp_path, ["2021-03"]).columns) == list(EXPECTED_TYPES)


def test_read_names_period_missing_from_manifest(tmp_path):
    write_months(tmp_path, ["2021-03"])

    with pytest.raises(ValueError, match="2021-07"):
        on_time.read_on_time(tmp_path, ["2021-03", "2021-07"])


def test_read_no_periods_returns_empty_frame_with_requested_columns(tmp_path):
    frame = on_time.read_on_time(tmp_path, [], ["YEAR"])

    assert list(frame.columns) == ["YEAR"]
    assert frame.empty
