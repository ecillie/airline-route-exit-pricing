import io
import zipfile

import pandas as pd
import pyarrow.parquet as pq
import pytest

from airline_research.business_model import cli as business_cli
from airline_research.business_model import data as business_data
from airline_research.business_model import download as business_download
from airline_research.dataset_builder import flights_pipeline, identify_exits
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.on_time import ON_TIME_SCHEMA, download_on_time
from airline_research.route_exits import data as route_data
from airline_research.route_exits import download as route_download
from airline_research.route_exits.domain import MonthlyExitOptions

BASE = {
    "MKT_UNIQUE_CARRIER": "AA",
    "OP_UNIQUE_CARRIER": "MQ",
    "ORIGIN": "DFW",
    "DEST": "LAX",
    "DEP_DELAY_NEW": "5.00",
    "DEP_DEL15": "0.00",
    "ARR_DELAY_NEW": "12.00",
    "ARR_DEL15": "0.00",
    "CANCELLED": "0.00",
    "DIVERTED": "0.00",
}


def make_zip(year: int, month: int, rows: list[dict[str, str]]) -> bytes:
    lines = [",".join(ON_TIME_SCHEMA.names)]
    for overrides in rows:
        values = {**BASE, **overrides, "YEAR": str(year), "MONTH": str(month)}
        lines.append(",".join(values[name] for name in ON_TIME_SCHEMA.names))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("T_ONTIME_MARKETING.csv", "\n".join(lines) + "\n")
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
    """Serves one synthetic month per request; rows may differ by (year, month)."""

    def __init__(self, rows_by_month=None):
        self.rows_by_month = rows_by_month or {}
        self.months: list[tuple[int, int]] = []
        self.headers: dict[str, str] = {}

    def get(self, url, **kwargs):
        return FakeResponse(text=FORM_PAGE, url=url)

    def post(self, url, **kwargs):
        key = (int(kwargs["data"]["cboYear"]), int(kwargs["data"]["cboPeriod"]))
        self.months.append(key)
        return FakeResponse(body=make_zip(*key, self.rows_by_month.get(key, [{}])))


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "on_time"


def fetch(folder, rows_by_month, start, end):
    download_on_time(folder, start=start, end=end, session=FakeSession(rows_by_month))


def files(path):
    return sorted(p.name for p in path.iterdir())


def test_route_exits_download_month_writes_only_parquet_and_manifest(folder):
    session = FakeSession()

    route_download.download_marketing_month(session, folder, 2021, 1)
    route_download.download_marketing_month(session, folder, 2021, 2)

    assert files(folder) == ["2021-01.parquet", "2021-02.parquet", "manifest.json"]
    assert session.months == [(2021, 1), (2021, 2)]


def test_route_exits_download_month_skips_a_recorded_month(folder):
    session = FakeSession()

    route_download.download_marketing_month(session, folder, 2021, 1)
    route_download.download_marketing_month(session, folder, 2021, 1)

    assert session.months == [(2021, 1)]


def test_route_exits_ensure_downloads_the_requested_range_into_the_marketing_folder(
    folder, monkeypatch
):
    session = FakeSession()
    monkeypatch.setattr(route_download.requests, "Session", lambda: session)

    route_download.ensure_marketing_data_with_options(
        MonthlyExitOptions(marketing_data=folder, start_month="2021-01", end_month="2021-03")
    )

    assert session.months == [(2021, 1), (2021, 2), (2021, 3)]
    assert files(folder) == [
        "2021-01.parquet",
        "2021-02.parquet",
        "2021-03.parquet",
        "manifest.json",
    ]


def test_route_exits_ensure_infers_the_years_from_the_t100_manifest(tmp_path, monkeypatch):
    t100 = tmp_path / "t100"
    t100.mkdir()
    (t100 / "manifest.json").write_text(
        '{"periods": {"2021": {"file": "2021.parquet", "rows": 1, "sha256": "x", '
        '"url": "u", "downloaded_at": "t"}}}'
    )
    session = FakeSession()
    monkeypatch.setattr(route_download.requests, "Session", lambda: session)

    route_download.ensure_marketing_data_with_options(
        MonthlyExitOptions(t100=(t100,), marketing_data=tmp_path / "on_time")
    )

    assert session.months == [(2021, month) for month in range(1, 13)]


def test_route_exits_loader_builds_monthly_routes_from_the_manifest_months(folder):
    fetch(
        folder,
        {
            (2021, 1): [{}, {}, {"CANCELLED": "1.00"}, {"ORIGIN": "LAX", "DEST": "DFW"}],
            (2021, 2): [{}, {"MKT_UNIQUE_CARRIER": "UA", "OP_UNIQUE_CARRIER": "UA"}],
            (2021, 3): [{}],
        },
        "2021-01",
        "2021-03",
    )
    options = MonthlyExitOptions(
        marketing_data=folder, start_month="2021-01", end_month="2021-02", min_active_departures=1
    )

    monthly, operator_detail, rows = route_data.load_marketing_monthly_routes_with_options(options)

    assert rows == 6
    assert monthly["month"].astype(str).tolist() == ["2021-01", "2021-02", "2021-02"]
    assert monthly["carrier"].tolist() == ["AA", "AA", "UA"]
    assert monthly["route"].tolist() == ["DFW-LAX", "DFW-LAX", "DFW-LAX"]
    assert monthly["departures"].tolist() == [3, 1, 1]
    assert monthly["scheduled_flights"].tolist() == [4, 1, 1]
    assert operator_detail["operator"].tolist() == ["MQ", "MQ", "UA"]
    assert operator_detail["flights"].tolist() == [4, 1, 1]
    assert operator_detail["performed_flights"].tolist() == [3, 1, 1]
    assert isinstance(monthly["month"].dtype, pd.PeriodDtype)
    assert monthly["departures"].dtype == "int64"
    assert monthly["scheduled_flights"].dtype == "int64"
    assert monthly["seats"].dtype == "float64"
    assert monthly["passengers"].dtype == "float64"
    assert monthly["active"].dtype == "bool"
    assert operator_detail["flights"].dtype == "int64"
    assert operator_detail["performed_flights"].dtype == "int64"


def test_route_exits_loader_accepts_a_range_wider_than_the_manifest(folder):
    fetch(folder, {}, "2021-01", "2021-01")

    monthly, _, _ = route_data.load_marketing_monthly_routes_with_options(
        MonthlyExitOptions(marketing_data=folder, start_month="2019-01", end_month="2030-12")
    )

    assert monthly["month"].astype(str).tolist() == ["2021-01"]


def test_route_exits_loader_ignores_stray_zip_files_and_reports_no_months(folder):
    folder.mkdir()
    (folder / "Marketing_Carrier_On_Time_2021_1.zip").write_bytes(make_zip(2021, 1, [{}]))

    with pytest.raises(FileNotFoundError):
        route_data.load_marketing_monthly_routes_with_options(
            MonthlyExitOptions(marketing_data=folder)
        )


@pytest.mark.parametrize("found", [None, "cancelled", "CANCELED"])
def test_route_exits_loader_names_a_required_column_missing_under_its_exact_name(folder, found):
    fetch(folder, {}, "2021-01", "2021-01")
    path = folder / "2021-01.parquet"
    table = pq.read_table(path)
    if found is None:
        table = table.drop_columns(["CANCELLED"])
    else:
        names = [found if name == "CANCELLED" else name for name in table.column_names]
        table = table.rename_columns(names)
    pq.write_table(table, path)

    with pytest.raises(ValueError, match="CANCELLED"):
        route_data.load_marketing_monthly_routes_with_options(
            MonthlyExitOptions(marketing_data=folder)
        )


def test_route_exits_loader_skips_a_month_missing_from_the_range(folder):
    fetch(folder, {}, "2021-01", "2021-01")
    fetch(folder, {}, "2021-03", "2021-03")

    monthly, _, rows = route_data.load_marketing_monthly_routes_with_options(
        MonthlyExitOptions(marketing_data=folder, start_month="2021-01", end_month="2021-03")
    )

    assert monthly["month"].astype(str).tolist() == ["2021-01", "2021-03"]
    assert rows == 2


def test_manifest_records_one_parquet_per_month(folder):
    fetch(folder, {}, "2021-01", "2021-02")

    assert sorted(read_manifest(folder)) == ["2021-01", "2021-02"]


ON_TIME_ROW = {"DEP_DEL15": "0.00", "ARR_DEL15": "0.00"}
LATE_ROW = {"DEP_DEL15": "1.00", "ARR_DEL15": "1.00"}
CANCELLED_ROW = {"CANCELLED": "1.00", "DEP_DEL15": "", "ARR_DEL15": ""}
DIVERTED_ROW = {"DIVERTED": "1.00", "ARR_DEL15": ""}


def test_business_model_collect_writes_only_into_on_time_and_counts_reuse(tmp_path, monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(business_download.requests, "Session", lambda: session)

    def run(**kwargs):
        return business_download.collect(
            root=tmp_path, start_year=2021, end_year=2021, datasets=["on_time"], **kwargs
        )

    first, second, forced = run(), run(), run(force=True)

    assert first == {"downloaded": 12, "reused": 0}
    assert second == {"downloaded": 0, "reused": 12}
    assert forced == {"downloaded": 12, "reused": 0}
    assert files(tmp_path) == ["on_time"]
    assert files(tmp_path / "on_time") == [
        *(f"2021-{month:02d}.parquet" for month in range(1, 13)),
        "manifest.json",
    ]


def test_business_model_loader_computes_punctuality_from_the_manifest_months(folder):
    month_rows = [ON_TIME_ROW, LATE_ROW, CANCELLED_ROW, DIVERTED_ROW]
    rows_by_month = {
        (2021, 1): month_rows,
        (2021, 2): [ON_TIME_ROW, ON_TIME_ROW],
        (2021, 3): [{"OP_UNIQUE_CARRIER": "ZZ"}],
        (2022, 1): month_rows,
    }
    fetch(folder, rows_by_month, "2021-01", "2021-03")
    fetch(folder, rows_by_month, "2022-01", "2022-01")

    annual, rows = business_data.summarize_ontime_carrier_years(
        [folder], start_year=2021, end_year=2021, carriers={"MQ"}, min_months=3
    )

    assert rows == 7
    assert annual["carrier"].tolist() == ["MQ"]
    assert annual["year"].tolist() == [2021]
    assert annual["ontime_months"].tolist() == [2]
    assert annual["departure_punctuality_pct"].isna().all()
    assert annual["arrival_punctuality_pct"].isna().all()
    assert annual["year"].dtype == "int64"
    assert annual["departure_punctuality_pct"].dtype == "float64"
    assert annual["arrival_punctuality_pct"].dtype == "float64"
    assert annual["ontime_months"].dtype == "int64"

    annual, _ = business_data.summarize_ontime_carrier_years(
        [folder], start_year=2021, end_year=2021, carriers={"MQ"}, min_months=2
    )

    assert annual["departure_punctuality_pct"].tolist() == [pytest.approx(80.0)]
    assert annual["arrival_punctuality_pct"].tolist() == [pytest.approx(75.0)]
    assert annual["ontime_months"].tolist() == [2]
    assert annual["departure_punctuality_pct"].dtype == "float64"
    assert annual["arrival_punctuality_pct"].dtype == "float64"
    assert annual["ontime_months"].dtype == "int64"


def test_business_model_loader_uses_the_marketing_carrier_when_asked(folder):
    fetch(
        folder,
        {(2021, 1): [{**LATE_ROW, "MKT_UNIQUE_CARRIER": "UA", "OP_UNIQUE_CARRIER": "MQ"}]},
        "2021-01",
        "2021-01",
    )

    annual, _ = business_data.summarize_ontime_carrier_years(
        [folder],
        start_year=None,
        end_year=None,
        carriers=None,
        min_months=1,
        carrier_basis="marketing",
    )

    assert annual["carrier"].tolist() == ["UA"]
    assert annual["departure_punctuality_pct"].tolist() == [0.0]


def test_business_model_loader_returns_empty_for_a_folder_without_months(tmp_path):
    annual, rows = business_data.summarize_ontime_carrier_years(
        [tmp_path / "absent"], start_year=None, end_year=None, carriers=None, min_months=12
    )

    assert rows == 0
    assert annual.empty
    assert list(annual.columns) == [
        "carrier",
        "year",
        "departure_punctuality_pct",
        "arrival_punctuality_pct",
        "ontime_months",
    ]


def test_business_model_default_input_is_the_on_time_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert business_cli._default_ontime_inputs() == []

    (tmp_path / "data/raw/on_time").mkdir(parents=True)

    assert business_cli._default_ontime_inputs() == ["data/raw/on_time"]


def test_dataset_builder_reads_the_sixty_months_with_integer_keys(tmp_path):
    folder = tmp_path / "on_time"
    rows = [
        {},
        {"CANCELLED": "1.00"},
        {"OP_UNIQUE_CARRIER": "OO"},
        {"ORIGIN": "LAX", "DEST": "DFW", "MKT_UNIQUE_CARRIER": "UA", "OP_UNIQUE_CARRIER": "UA"},
    ]
    rows_by_month = {(year, month): rows for year in range(2021, 2026) for month in range(1, 13)}
    fetch(folder, rows_by_month, "2021-01", "2025-12")

    marketing, crosswalk = flights_pipeline.build_ontime_route_quarters(
        tmp_path, return_crosswalk=True
    )

    assert len(marketing) == 2 * 5 * 4
    q1 = marketing[(marketing["year"] == 2021) & (marketing["quarter"] == 1)]
    aa = q1[q1["carrier"] == "AA"]
    assert aa["route"].tolist() == ["DFW-LAX"]
    assert aa["scheduled_flights"].tolist() == [9]
    assert aa["performed_flights"].tolist() == [6]
    assert aa["cancellations"].tolist() == [3.0]
    assert marketing["year"].dtype == "int64"
    assert marketing["quarter"].dtype == "int8"
    assert marketing["scheduled_flights"].dtype == "int64"
    assert marketing["performed_flights"].dtype == "int8"
    assert marketing["cancellations"].dtype == "float64"
    assert crosswalk["year"].dtype == "int64"
    assert crosswalk["quarter"].dtype == "int8"
    assert crosswalk["attribution_share"].dtype == "float64"
    mq = crosswalk[
        (crosswalk["year"] == 2021)
        & (crosswalk["quarter"] == 1)
        & (crosswalk["operating_carrier"] == "MQ")
    ]
    assert mq["marketing_carrier"].tolist() == ["AA"]
    assert mq["attribution_share"].tolist() == [1.0]


def test_dataset_builder_names_a_month_missing_from_the_manifest(tmp_path):
    fetch(tmp_path / "on_time", {}, "2021-01", "2021-01")

    with pytest.raises(ValueError, match="2021-02"):
        flights_pipeline.build_ontime_route_quarters(tmp_path)


def test_dataset_builder_exit_options_point_at_the_on_time_folder(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(
        identify_exits,
        "run_monthly_exit_analysis",
        lambda options: seen.append(options) or (pd.DataFrame(), 0),
    )

    identify_exits.exits_pipeline_with_raw(tmp_path)

    assert seen[0].marketing_data == tmp_path / "on_time"
    assert seen[0].t100 == (str(tmp_path / "t100"),)
