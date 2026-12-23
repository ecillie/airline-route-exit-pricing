import io
import zipfile

import pandas as pd
import pyarrow as pa
import pytest

from airline_research.business_model import data as business_data
from airline_research.business_model import download as business_download
from airline_research.dataset_builder import flights_pipeline
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.db1b.schema import DB1B_SCHEMA, HEADER
from airline_research.ulcc import data as ulcc_data
from airline_research.ulcc import download as ulcc_download

BASE = {
    "Origin": "JFK",
    "Dest": "LAX",
    "OriginCountry": "US",
    "DestCountry": "US",
    "TkCarrier": "AA",
    "RPCarrier": "AA",
    "MktCoupons": "1",
    "Passengers": "1.00",
    "MktFare": "100.00",
    "MktDistance": "2475.00",
    "MktMilesFlown": "2400.00",
}


def make_zip(year: int, quarter: int, rows: list[dict[str, str]]) -> bytes:
    lines = [",".join(f'"{name}"' for name in HEADER) + ","]
    for overrides in rows:
        values = {**BASE, **overrides, "Year": str(year), "Quarter": str(quarter)}
        lines.append(
            ",".join(values.get(name, "0") if name in values else _default(name) for name in HEADER)
            + ","
        )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"DB1BMarket_{year}_{quarter}.csv", "\n".join(lines) + "\n")
    return buffer.getvalue()


def _default(name: str) -> str:
    return "X" if DB1B_SCHEMA.field(name).type == pa.string() else "0"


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
    """Serves one synthetic quarter per request; rows may differ by quarter."""

    def __init__(self, rows_by_quarter=None):
        self.rows_by_quarter = rows_by_quarter or {}
        self.urls: list[str] = []
        self.headers: dict[str, str] = {}

    def get(self, url, **kwargs):
        self.urls.append(url)
        year, quarter = url.rsplit("DB1BMarket_", 1)[1].removesuffix(".zip").split("_")
        rows = self.rows_by_quarter.get(f"{year}Q{quarter}", [{}])
        return FakeResponse(make_zip(int(year), int(quarter), rows))


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "db1b"


def fetch(folder, rows_by_quarter, start, end):
    from airline_research.ingestion.db1b import download_db1b

    download_db1b(folder, start=start, end=end, session=FakeSession(rows_by_quarter))


def files(path):
    return sorted(p.name for p in path.iterdir())


def test_ulcc_download_writes_only_parquet_and_manifest_into_the_folder(folder):
    session = FakeSession()

    ulcc_download.download_db1b(session, folder, pd.Period("2021Q1"), pd.Period("2021Q2"))

    assert files(folder) == ["2021Q1.parquet", "2021Q2.parquet", "manifest.json"]
    assert len(session.urls) == 2


def test_ulcc_download_caps_the_range_at_the_last_published_quarter(folder):
    session = FakeSession()

    ulcc_download.download_db1b(session, folder, pd.Period("2025Q1"), pd.Period("2026Q4"))

    assert sorted(read_manifest(folder)) == ["2025Q1", "2025Q2"]


def test_business_model_collect_writes_only_into_db1b_and_counts_reuse(tmp_path, monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(business_download.requests, "Session", lambda: session)

    first = business_download.collect(
        root=tmp_path, start_year=2021, end_year=2021, datasets=["db1b"]
    )
    second = business_download.collect(
        root=tmp_path, start_year=2021, end_year=2021, datasets=["db1b"]
    )
    forced = business_download.collect(
        root=tmp_path, start_year=2021, end_year=2021, datasets=["db1b"], force=True
    )

    assert first == {"downloaded": 4, "reused": 0}
    assert second == {"downloaded": 0, "reused": 4}
    assert forced == {"downloaded": 4, "reused": 0}
    assert files(tmp_path) == ["db1b"]
    assert files(tmp_path / "db1b") == [f"2021Q{q}.parquet" for q in range(1, 5)] + [
        "manifest.json"
    ]


def test_ulcc_loader_aggregates_manifest_quarters_inside_the_range(folder):
    fetch(
        folder,
        {
            "2021Q1": [
                {"MktFare": "100.00", "Passengers": "2.00"},
                {"MktFare": "400.00", "Passengers": "1.00"},
                {"MktFare": ""},
            ],
            "2021Q2": [{"MktFare": "300.00", "Passengers": "1.00"}],
            "2021Q3": [{"MktFare": "900.00"}],
        },
        "2021Q1",
        "2021Q3",
    )

    result, rows = ulcc_data.load_db1b_aggregated([str(folder)], "2021Q1", "2021Q2", 0, 1000)

    assert rows == 3
    assert result["quarter"].astype(str).tolist() == ["2021Q1", "2021Q2"]
    assert result["db1b_records"].tolist() == [2, 1]
    assert result["sampled_passengers"].tolist() == [3.0, 1.0]
    assert result["db1b_distance"].tolist() == [2400.0, 2400.0]
    assert result["airport_1"].tolist() == ["JFK", "JFK"]
    assert result["average_fare"].tolist() == [200.0, 300.0]
    assert isinstance(result["quarter"].dtype, pd.PeriodDtype)
    assert result["sampled_passengers"].dtype == "float64"
    assert result["average_fare"].dtype == "float64"


def test_ulcc_loader_accepts_a_range_wider_than_the_manifest(folder):
    fetch(folder, {}, "2021Q1", "2021Q1")

    result, _ = ulcc_data.load_db1b_aggregated([str(folder)], "2019Q1", "2030Q4", 0, 1000)

    assert result["quarter"].astype(str).tolist() == ["2021Q1"]


def test_ulcc_loader_ignores_stray_zip_files_and_reports_no_quarters(folder):
    folder.mkdir()
    (folder / "DB1BMarket_2021Q1.zip").write_bytes(make_zip(2021, 1, [{}]))

    with pytest.raises(FileNotFoundError):
        ulcc_data.load_db1b_aggregated([str(folder)], "2021Q1", "2021Q1", 0, 1000)


def test_business_model_loader_weights_fares_and_keeps_numeric_dtypes(folder):
    rows = [
        {"MktFare": "100.00", "Passengers": "3.00"},
        {"MktFare": "200.00", "Passengers": "1.00"},
        {"MktFare": "999.00", "OriginCountry": "CA"},
        {"MktFare": "50.00", "TkCarrier": "ZZ"},
    ]
    fetch(
        folder,
        {f"{year}Q{q}": rows for year in (2021, 2022) for q in (1, 2)},
        "2021Q1",
        "2021Q2",
    )
    fetch(folder, {"2022Q1": rows}, "2022Q1", "2022Q1")

    result, rows_read = business_data.summarize_db1b_carrier_years(
        [folder], start_year=2021, end_year=2021, carriers={"AA"}, min_quarters=2
    )

    assert rows_read == 8
    assert result["carrier"].tolist() == ["AA"]
    assert result["year"].tolist() == [2021]
    assert result["db1b_quarters"].tolist() == [2]
    assert result["db1b_average_fare_usd"].tolist() == [pytest.approx(125.0)]
    assert result["year"].dtype == "int64"
    assert result["db1b_average_fare_usd"].dtype == "float64"


def test_business_model_loader_blanks_the_fare_below_the_minimum_quarters(folder):
    fetch(folder, {}, "2021Q1", "2021Q1")

    result, _ = business_data.summarize_db1b_carrier_years(
        [folder], start_year=None, end_year=None, carriers=None, min_quarters=4
    )

    assert result["db1b_quarters"].tolist() == [1]
    assert result["db1b_average_fare_usd"].isna().all()


def test_business_model_loader_skips_a_missing_folder(tmp_path):
    result, rows_read = business_data.summarize_db1b_carrier_years(
        [tmp_path / "absent"], start_year=None, end_year=None, carriers=None, min_quarters=1
    )

    assert rows_read == 0
    assert result.empty


def test_dataset_builder_reads_the_published_quarters_with_integer_keys(tmp_path):
    folder = tmp_path / "db1b"
    rows = [
        {"MktFare": "100.00", "Passengers": "3.00"},
        {"MktFare": "200.00", "Passengers": "1.00"},
        {"MktFare": "999.00", "MktCoupons": "2"},
    ]
    fetch(
        folder,
        {f"{y}Q{q}": rows for y in range(2021, 2026) for q in range(1, 5)},
        "2021Q1",
        "2025Q2",
    )

    result = flights_pipeline.build_db1b_route_quarters(tmp_path)

    assert len(result) == 18
    assert result["year"].dtype == "int64"
    assert result["quarter"].dtype == "int64"
    assert result["db1b_passengers"].dtype == "float64"
    assert result["avg_fare"].dtype == "float64"
    assert result["db1b_passengers"].eq(4.0).all()
    assert result["avg_fare"].eq(125.0).all()
    assert result["carrier"].eq("AA").all()
    assert result["route"].eq("JFK-LAX").all()


def test_dataset_builder_names_a_quarter_missing_from_the_manifest(tmp_path):
    fetch(tmp_path / "db1b", {}, "2021Q1", "2021Q1")

    with pytest.raises(ValueError, match="2021Q2"):
        flights_pipeline.build_db1b_route_quarters(tmp_path)
