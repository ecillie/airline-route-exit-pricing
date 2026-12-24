import csv
import io
import zipfile

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.business_model import data as business_data
from airline_research.business_model import download as business_download
from airline_research.dataset_builder import flights_pipeline
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.t100 import T100_SCHEMA, download_t100
from airline_research.route_exits import data as route_data
from airline_research.route_exits.domain import MonthlyExitOptions
from airline_research.ulcc import data as ulcc_data
from airline_research.ulcc import download as ulcc_download

BASE = {
    "ORIGIN": "JFK",
    "DEST": "LAX",
    "UNIQUE_CARRIER": "AA",
    "UNIQUE_CARRIER_NAME": "American Airlines Inc.",
    "ORIGIN_CITY_NAME": "New York, NY",
    "DEST_CITY_NAME": "Los Angeles, CA",
    "CLASS": "F",
    "DEPARTURES_SCHEDULED": "10.00",
    "DEPARTURES_PERFORMED": "10.00",
    "SEATS": "1000.00",
    "PASSENGERS": "800.00",
    "DISTANCE": "2475.00",
    "AIR_TIME": "3000.00",
    "QUARTER": "1",
    "MONTH": "1",
    "PAYLOAD": "50000.00",
}


def _default(name: str) -> str:
    return "X" if T100_SCHEMA.field(name).type == pa.string() else "0"


def make_zip(year: int, rows: list[dict[str, str]]) -> bytes:
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(T100_SCHEMA.names)
    for overrides in rows:
        values = {**BASE, **overrides, "YEAR": str(year)}
        writer.writerow([values.get(name, _default(name)) for name in T100_SCHEMA.names])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"T100_{year}.csv", text.getvalue())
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


FORM_PAGE = (
    '<form name="Form1">'
    '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="vs" />'
    '<input type="hidden" name="__VIEWSTATEGENERATOR" id="__VIEWSTATEGENERATOR" value="gen" />'
    '<input type="hidden" name="__EVENTVALIDATION" id="__EVENTVALIDATION" value="ev" />'
    "</form>"
)


class FakeSession:
    """Serves one synthetic year per request; rows may differ by year."""

    def __init__(self, rows_by_year=None):
        self.rows_by_year = rows_by_year or {}
        self.years: list[int] = []
        self.headers: dict[str, str] = {}

    def get(self, url, **kwargs):
        return FakeResponse(text=FORM_PAGE, url=url)

    def post(self, url, **kwargs):
        year = int(kwargs["data"]["cboYear"])
        self.years.append(year)
        return FakeResponse(body=make_zip(year, self.rows_by_year.get(year, [{}])))


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "t100"


def fetch(folder, rows_by_year, start, end):
    download_t100(folder, start=start, end=end, session=FakeSession(rows_by_year))


def files(path):
    return sorted(p.name for p in path.iterdir())


def test_ulcc_download_writes_only_parquet_and_manifest_into_the_folder(folder):
    session = FakeSession()

    ulcc_download.download_t100_year(session, folder, 2021)
    ulcc_download.download_t100_year(session, folder, 2022)

    assert files(folder) == ["2021.parquet", "2022.parquet", "manifest.json"]
    assert session.years == [2021, 2022]


def test_ulcc_download_skips_a_recorded_year(folder):
    session = FakeSession()

    ulcc_download.download_t100_year(session, folder, 2021)
    ulcc_download.download_t100_year(session, folder, 2021)

    assert session.years == [2021]


def test_business_model_collect_writes_only_into_t100_and_counts_reuse(tmp_path, monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(business_download.requests, "Session", lambda: session)

    def run(**kwargs):
        return business_download.collect(
            root=tmp_path, start_year=2021, end_year=2022, datasets=["t100"], **kwargs
        )

    first, second, forced = run(), run(), run(force=True)

    assert first == {"downloaded": 2, "reused": 0}
    assert second == {"downloaded": 0, "reused": 2}
    assert forced == {"downloaded": 2, "reused": 0}
    assert files(tmp_path) == ["t100"]
    assert files(tmp_path / "t100") == ["2021.parquet", "2022.parquet", "manifest.json"]


def test_ulcc_loader_aggregates_manifest_quarters_inside_the_range(folder):
    fetch(
        folder,
        {
            2021: [
                {"QUARTER": "1", "DEPARTURES_PERFORMED": "10.00", "DISTANCE": "2400.00"},
                {"QUARTER": "1", "DEPARTURES_PERFORMED": "5.00", "DISTANCE": "2500.00"},
                {"QUARTER": "2", "DEPARTURES_PERFORMED": "7.00"},
                {"QUARTER": "3", "DEPARTURES_PERFORMED": "9.00"},
            ],
            2022: [{"QUARTER": "1"}],
        },
        "2021",
        "2022",
    )

    result, rows = ulcc_data.load_t100_aggregated([str(folder)], "2021Q1", "2021Q2")

    assert rows == 3
    assert result["quarter"].astype(str).tolist() == ["2021Q1", "2021Q2"]
    assert result["carrier"].tolist() == ["AA", "AA"]
    assert result["airport_1"].tolist() == ["JFK", "JFK"]
    assert result["airport_2"].tolist() == ["LAX", "LAX"]
    assert result["departures"].tolist() == [15.0, 7.0]
    assert result["seats"].tolist() == [2000.0, 1000.0]
    assert result["passengers"].tolist() == [1600.0, 800.0]
    assert result["distance"].tolist() == [2450.0, 2475.0]
    assert isinstance(result["quarter"].dtype, pd.PeriodDtype)
    assert result["departures"].dtype == "float64"
    assert result["seats"].dtype == "float64"
    assert result["passengers"].dtype == "float64"
    assert result["distance"].dtype == "float64"
    assert result["arr_delay_total"].dtype == "float64"
    assert result["cancellations"].dtype == "float64"
    assert result["active"].dtype == "bool"


def test_ulcc_loader_accepts_a_range_wider_than_the_manifest(folder):
    fetch(folder, {}, "2021", "2021")

    result, _ = ulcc_data.load_t100_aggregated([str(folder)], "2019Q1", "2030Q4")

    assert result["quarter"].astype(str).tolist() == ["2021Q1"]


def test_ulcc_loader_ignores_stray_zip_files_and_reports_no_years(folder):
    folder.mkdir()
    (folder / "T100_Domestic_Segment_2021.zip").write_bytes(make_zip(2021, [{}]))

    with pytest.raises(FileNotFoundError):
        ulcc_data.load_t100_aggregated([str(folder)], "2021Q1", "2021Q4")


def test_business_model_loader_keeps_scheduled_passenger_rows_and_numeric_dtypes(folder):
    rows = [
        {"DEPARTURES_PERFORMED": "10.00", "SEATS": "1000.00", "PASSENGERS": "800.00"},
        {
            "DEPARTURES_PERFORMED": "20.00",
            "SEATS": "3000.00",
            "PASSENGERS": "1500.00",
            "ORIGIN": "LAX",
            "DEST": "SFO",
            "DISTANCE": "337.00",
        },
        {"CLASS": "G", "DEPARTURES_PERFORMED": "99.00"},
        {"UNIQUE_CARRIER": "ZZ"},
    ]
    fetch(folder, {2021: rows, 2022: rows}, "2021", "2022")

    totals, top, stats = business_data.summarize_t100_carrier_years(
        [folder], start_year=2021, end_year=2021, carriers={"AA"}, min_departures=1
    )

    assert stats == {"files": 1, "rows_read": 4, "rows_kept": 2}
    assert totals["carrier"].tolist() == ["AA"]
    assert totals["carrier_name"].tolist() == ["American Airlines Inc."]
    assert totals["year"].tolist() == [2021]
    assert totals["departures"].tolist() == [30.0]
    assert totals["passengers"].tolist() == [2300.0]
    assert totals["origin_airports"].tolist() == [2]
    assert totals["total_destinations"].tolist() == [3]
    assert totals["asm"].tolist() == [pytest.approx(1000 * 2475 + 3000 * 337)]
    assert totals["year"].dtype == "int64"
    for name in (
        "departures",
        "passengers",
        "asm",
        "rpm",
        "departure_miles",
        "air_time_minutes",
        "days_in_year",
        "network_density_departures_per_airport_day",
        "average_sector_miles",
        "load_factor_pct",
        "aircraft_hours",
    ):
        assert totals[name].dtype == "float64", name
    assert totals["origin_airports"].dtype == "int64"
    assert totals["total_destinations"].dtype == "int64"
    assert top["airport"].tolist() == ["LAX", "JFK"]
    assert top["departures"].dtype == "float64"
    assert top["airport_rank"].dtype == "float64"
    assert top["year"].dtype == "int64"


def test_business_model_loader_reports_a_folder_without_years(tmp_path):
    with pytest.raises(FileNotFoundError):
        business_data.summarize_t100_carrier_years(
            [tmp_path / "absent"], start_year=None, end_year=None, carriers=None, min_departures=1
        )


def test_dataset_builder_reads_the_five_years_with_integer_keys(tmp_path):
    folder = tmp_path / "t100"
    rows = [
        {"QUARTER": "1", "DEPARTURES_PERFORMED": "10.00", "DISTANCE": "2400.00"},
        {"QUARTER": "1", "DEPARTURES_PERFORMED": "5.00", "DISTANCE": "2500.00"},
        {"QUARTER": "2", "DEPARTURES_PERFORMED": "7.00"},
    ]
    fetch(folder, {year: rows for year in range(2021, 2026)}, "2021", "2025")

    result = flights_pipeline.build_t100_route_quarters(tmp_path)

    assert len(result) == 10
    assert result["year"].dtype == "int64"
    assert result["quarter"].dtype == "int64"
    for name in ("departures", "scheduled_departures", "seats", "t100_passengers"):
        assert result[name].dtype == "float64", name
    assert result["t100_distance"].dtype == "float64"
    assert result["payload"].dtype == "float64"
    q1 = result[(result["year"] == 2021) & (result["quarter"] == 1)]
    assert q1["departures"].tolist() == [15.0]
    assert q1["t100_distance"].tolist() == [2450.0]
    assert result["carrier"].eq("AA").all()
    assert result["route"].eq("JFK-LAX").all()


def test_dataset_builder_names_a_year_missing_from_the_manifest(tmp_path):
    fetch(tmp_path / "t100", {}, "2021", "2021")

    with pytest.raises(ValueError, match="2022"):
        flights_pipeline.build_t100_route_quarters(tmp_path)


def test_route_exits_loader_builds_monthly_routes_from_the_manifest_years(folder):
    fetch(
        folder,
        {
            2021: [
                {"MONTH": "1", "DEPARTURES_PERFORMED": "10.00"},
                {"MONTH": "1", "DEPARTURES_PERFORMED": "5.00"},
                {"MONTH": "2", "DEPARTURES_PERFORMED": "8.00"},
                {"MONTH": "3", "DEPARTURES_PERFORMED": "9.00"},
                {"MONTH": "1", "CLASS": "G"},
            ],
            2022: [{"MONTH": "1"}],
        },
        "2021",
        "2022",
    )
    options = MonthlyExitOptions(
        t100=(folder,), start_month="2021-01", end_month="2021-02", min_active_departures=1
    )

    monthly, rows = route_data.load_monthly_routes_with_options(options)

    assert rows == 5
    assert monthly["month"].astype(str).tolist() == ["2021-01", "2021-02"]
    assert monthly["carrier"].tolist() == ["AA", "AA"]
    assert monthly["route"].tolist() == ["JFK-LAX", "JFK-LAX"]
    assert monthly["departures"].tolist() == [15.0, 8.0]
    assert monthly["seats"].tolist() == [2000.0, 1000.0]
    assert monthly["passengers"].tolist() == [1600.0, 800.0]
    assert isinstance(monthly["month"].dtype, pd.PeriodDtype)
    assert monthly["departures"].dtype == "float64"
    assert monthly["seats"].dtype == "float64"
    assert monthly["passengers"].dtype == "float64"
    assert monthly["active"].dtype == "bool"


def test_route_exits_loader_accepts_a_range_wider_than_the_manifest(folder):
    fetch(folder, {}, "2021", "2021")

    monthly, _ = route_data.load_monthly_routes_with_options(
        MonthlyExitOptions(t100=(folder,), start_month="2019-01", end_month="2030-12")
    )

    assert monthly["month"].astype(str).tolist() == ["2021-01"]


def test_route_exits_loader_reports_no_years(folder):
    folder.mkdir()
    (folder / "T100_Domestic_Segment_2021.zip").write_bytes(make_zip(2021, [{}]))

    with pytest.raises(FileNotFoundError):
        route_data.load_monthly_routes_with_options(MonthlyExitOptions(t100=(folder,)))


@pytest.mark.parametrize("found", [None, "seats", "TOTAL_SEATS"])
def test_route_exits_loader_names_a_required_column_missing_under_its_exact_name(folder, found):
    fetch(folder, {}, "2021", "2021")
    path = folder / "2021.parquet"
    table = pq.read_table(path)
    if found is None:
        table = table.drop_columns(["SEATS"])
    else:
        table = table.rename_columns([found if n == "SEATS" else n for n in table.column_names])
    pq.write_table(table, path)

    with pytest.raises(ValueError, match="SEATS"):
        route_data.load_monthly_routes_with_options(MonthlyExitOptions(t100=(folder,)))


def test_manifest_records_one_parquet_per_year(folder):
    fetch(folder, {}, "2021", "2022")

    assert sorted(read_manifest(folder)) == ["2021", "2022"]
