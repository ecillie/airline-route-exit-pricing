"""The Form 41 and CBD loaders of business_model read typed Parquet folders recorded by ingestion.

Every fixture is written through the real schemas and the real manifest helper, so a loader that
ignores the manifest, the schema names or the year range fails here.
"""

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.business_model import cli
from airline_research.business_model import data as business_data
from airline_research.business_model.domain import BusinessModelOptions
from airline_research.ingestion.b43 import B43_SCHEMA
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.custom import ingest_custom
from airline_research.ingestion.p6 import P6_SCHEMA
from airline_research.ingestion.p10 import P10_SCHEMA
from airline_research.ingestion.p12 import P12_SCHEMA

AA = "American Airlines Inc."
DL = "Delta Air Lines Inc."
DEFAULT_DL = "Delta Air Lines"  # the business_model default name used when the file has none


def write_year(folder, schema, year, rows):
    """Record one year of ``rows`` (dicts by schema name) as typed Parquet with a manifest entry."""
    folder.mkdir(parents=True, exist_ok=True)
    columns = {
        field.name: pa.array(
            [row.get(field.name, "" if field.type == pa.string() else None) for row in rows],
            type=field.type,
        )
        for field in schema
    }
    staged = folder / f".{year}.stage"
    pq.write_table(pa.table(columns, schema=schema), staged)
    record_period(
        folder, str(year), staged, rows=len(rows), url="synthetic", downloaded_at="2024-01-01"
    )


# ---------------------------------------------------------------- Form 41 P-1.2 and P-6


def money_row(carrier, name, region, quarter, year, **values):
    return {
        "UNIQUE_CARRIER": carrier,
        "UNIQUE_CARRIER_NAME": name,
        "REGION": region,
        "QUARTER": quarter,
        "YEAR": year,
        **values,
    }


def p12_values(scale):
    return {
        "TRANS_REV_PAX": 50.0 * scale,
        "PROP_BAG": 5.0 * scale,
        "RES_CANCEL_FEES": 2.0 * scale,
        "OP_REVENUES": 200.0 * scale,
        "OP_EXPENSES": 100.0 * scale,
    }


def p12_rows(year):
    if year == 2020:
        return [money_row("AA", AA, "D", q, 2020, **p12_values(0.01)) for q in (1, 2, 3, 4)]
    if year == 2022:
        # No domestic row at all: the loader keeps every row of such a file.
        return [
            money_row("WN", "Southwest", "I", q, 2022, **p12_values(0.03)) for q in (1, 2, 3, 4)
        ]
    rows = [money_row("AA", AA, "D", q, 2021, **p12_values(1)) for q in (1, 2, 3, 4)]
    rows += [money_row("AA", AA, "I", q, 2021, **p12_values(90)) for q in (1, 2, 3, 4)]
    rows += [money_row("DL", "", "D", q, 2021, **p12_values(0.1)) for q in (1, 2, 3)]
    rows += [money_row("DL", "", "D", 2, 2021, **p12_values(0.1))]
    ual = {**p12_values(0.2), "OP_EXPENSES": None}
    rows += [money_row("UA", "United Air Lines Inc.", "D", q, 2021, **ual) for q in (1, 2, 3, 4)]
    rows += [money_row("", "Nameless", "D", 1, 2021, **p12_values(7))]
    return rows


def p6_rows(year):
    def row(carrier, name, region, quarter, salaries):
        return money_row(carrier, name, region, quarter, year, SALARIES_BENEFITS=salaries)

    if year == 2020:
        return [row("AA", AA, "D", q, 0.5) for q in (1, 2, 3, 4)]
    return (
        [row("AA", AA, "D", q, 10.0) for q in (1, 2, 3, 4)]
        + [row("AA", AA, "I", q, 900.0) for q in (1, 2, 3, 4)]
        + [row("DL", DL, "D", q, 4.0) for q in (1, 2, 3)]
        + [row("DL", DL, "D", 3, 4.0)]
        + [row("UA", "United Air Lines Inc.", "D", q, None) for q in (1, 2, 3, 4)]
    )


@pytest.fixture
def p12_folder(tmp_path):
    folder = tmp_path / "p12"
    for year in (2020, 2021, 2022):
        write_year(folder, P12_SCHEMA, year, p12_rows(year))
    return folder


@pytest.fixture
def p6_folder(tmp_path):
    folder = tmp_path / "p6"
    for year in (2020, 2021):
        write_year(folder, P6_SCHEMA, year, p6_rows(year))
    return folder


def by_carrier(frame):
    return frame.set_index(["carrier", "year"])


def test_p12_scales_domestic_complete_years_and_keeps_incomplete_quarters_nan(p12_folder):
    frame, rows_read = business_data.summarize_p12_carrier_years(
        [p12_folder], start_year=2021, end_year=2021, carriers=None
    )

    assert rows_read == len(p12_rows(2021))
    assert list(frame["carrier"]) == ["AA", "DL", "UA"]
    assert list(frame["year"]) == [2021, 2021, 2021]
    # DL has no name in the file: the default name fills in; the blank-carrier row is dropped.
    assert list(frame["carrier_name"]) == [AA, DEFAULT_DL, "United Air Lines Inc."]
    metrics = by_carrier(frame)
    aa = metrics.loc[("AA", 2021)]
    # Thousands of dollars times 1000, four domestic quarters; the 90x "I" rows stay out.
    assert aa["operating_expense_usd"] == 400_000.0
    assert aa["passenger_revenue_usd"] == 200_000.0
    assert aa["operating_revenue_usd"] == 800_000.0
    assert aa["baggage_fees_usd"] == 20_000.0
    assert aa["reservation_cancellation_fees_usd"] == 8_000.0
    assert aa["p12_quarters"] == 4
    dl = metrics.loc[("DL", 2021)]
    # Three distinct quarters (quarter 2 appears twice): every value is blanked.
    assert dl["p12_quarters"] == 3
    assert dl[[c for c in frame if c.endswith("_usd")]].isna().all()
    ua = metrics.loc[("UA", 2021)]
    # A column that is null in every quarter stays NaN rather than becoming 0.
    assert pd.isna(ua["operating_expense_usd"])
    assert ua["passenger_revenue_usd"] == pytest.approx(0.2 * 50 * 4 * 1000)
    assert ua["p12_quarters"] == 4


def test_p12_year_range_picks_manifest_years_and_domestic_fallback(p12_folder):
    everything, rows_read = business_data.summarize_p12_carrier_years(
        [p12_folder], start_year=None, end_year=None, carriers=None
    )
    assert rows_read == sum(len(p12_rows(year)) for year in (2020, 2021, 2022))
    assert sorted(zip(everything["carrier"], everything["year"], strict=True)) == [
        ("AA", 2020),
        ("AA", 2021),
        ("DL", 2021),
        ("UA", 2021),
        ("WN", 2022),
    ]
    metrics = by_carrier(everything)
    assert metrics.loc[("AA", 2020), "operating_expense_usd"] == pytest.approx(4_000.0)
    # 2022 has no domestic row, so its international rows are kept as they are.
    assert metrics.loc[("WN", 2022), "operating_expense_usd"] == pytest.approx(12_000.0)

    later, rows_later = business_data.summarize_p12_carrier_years(
        [p12_folder], start_year=2021, end_year=None, carriers=None
    )
    assert sorted(set(later["year"])) == [2021, 2022]
    assert rows_later == len(p12_rows(2021)) + len(p12_rows(2022))
    earlier, _ = business_data.summarize_p12_carrier_years(
        [p12_folder], start_year=None, end_year=2020, carriers=None
    )
    assert list(earlier["year"]) == [2020]


def test_p12_carrier_filter_keeps_only_requested_carriers(p12_folder):
    frame, _ = business_data.summarize_p12_carrier_years(
        [p12_folder], start_year=2021, end_year=2021, carriers={"UA", "DL"}
    )
    assert list(frame["carrier"]) == ["DL", "UA"]


def test_p12_reads_every_given_folder(tmp_path, p12_folder):
    second = tmp_path / "p12_other"
    write_year(second, P12_SCHEMA, 2019, [money_row("B6", "JetBlue", "D", 1, 2019)])
    frame, _ = business_data.summarize_p12_carrier_years(
        [p12_folder, second], start_year=None, end_year=2021, carriers={"B6", "AA"}
    )
    assert sorted(zip(frame["carrier"], frame["year"], strict=True)) == [
        ("AA", 2020),
        ("AA", 2021),
        ("B6", 2019),
    ]


def test_p12_dtypes(p12_folder):
    frame, _ = business_data.summarize_p12_carrier_years(
        [p12_folder], start_year=2021, end_year=2021, carriers=None
    )
    assert dict(frame.dtypes.astype(str)) == {
        "carrier": "string",
        "carrier_name": "string",
        "year": "int64",
        "operating_expense_usd": "float64",
        "passenger_revenue_usd": "float64",
        "operating_revenue_usd": "float64",
        "baggage_fees_usd": "float64",
        "reservation_cancellation_fees_usd": "float64",
        "p12_quarters": "int64",
    }


def test_p6_scales_domestic_complete_years_and_blanks_incomplete_quarters(p6_folder):
    frame, rows_read = business_data.summarize_p6_carrier_years(
        [p6_folder], start_year=2021, end_year=2021, carriers=None
    )
    assert rows_read == len(p6_rows(2021))
    assert list(frame["carrier"]) == ["AA", "DL", "UA"]
    metrics = by_carrier(frame)
    assert metrics.loc[("AA", 2021), "personnel_cost_usd"] == 40_000.0
    assert metrics.loc[("AA", 2021), "p6_quarters"] == 4
    assert pd.isna(metrics.loc[("DL", 2021), "personnel_cost_usd"])
    assert metrics.loc[("DL", 2021), "p6_quarters"] == 3
    assert pd.isna(metrics.loc[("UA", 2021), "personnel_cost_usd"])
    assert metrics.loc[("UA", 2021), "p6_quarters"] == 4

    both, _ = business_data.summarize_p6_carrier_years(
        [p6_folder], start_year=None, end_year=None, carriers={"AA"}
    )
    assert list(both["year"]) == [2020, 2021]
    assert list(both["personnel_cost_usd"]) == [2_000.0, 40_000.0]


def test_p6_dtypes(p6_folder):
    frame, _ = business_data.summarize_p6_carrier_years(
        [p6_folder], start_year=2021, end_year=2021, carriers=None
    )
    assert dict(frame.dtypes.astype(str)) == {
        "carrier": "string",
        "carrier_name": "string",
        "year": "int64",
        "personnel_cost_usd": "float64",
        "p6_quarters": "int64",
    }


@pytest.mark.parametrize("loader", ["summarize_p12_carrier_years", "summarize_p6_carrier_years"])
def test_money_loaders_return_the_same_empty_frame_without_a_manifest(loader, tmp_path):
    empty = tmp_path / "nothing"
    frame, rows_read = getattr(business_data, loader)(
        [empty], start_year=None, end_year=None, carriers=None
    )
    none_frame, none_rows = getattr(business_data, loader)(
        None, start_year=None, end_year=None, carriers=None
    )
    assert rows_read == none_rows == 0
    assert len(frame) == len(none_frame) == 0
    names = ["carrier", "carrier_name", "year"]
    fields = (
        [
            "operating_expense_usd",
            "passenger_revenue_usd",
            "operating_revenue_usd",
            "baggage_fees_usd",
            "reservation_cancellation_fees_usd",
        ]
        if loader == "summarize_p12_carrier_years"
        else ["personnel_cost_usd"]
    )
    assert list(frame.columns) == list(none_frame.columns) == names + fields


# ---------------------------------------------------------------------------- Form 41 P-10


def p10_row(year, carrier, name, entity, pilots, other, total):
    return {
        "YEAR": year,
        "UNIQUE_CARRIER": carrier,
        "UNIQUE_CARRIER_NAME": name,
        "ENTITY": entity,
        "PILOTS_COPILOTS": pilots,
        "OTHER_FLT_PERS": other,
        "TOTAL": total,
    }


def p10_rows(year):
    if year == 2020:
        return [p10_row(2020, "AA", AA, "D", 1, 1, 1)]
    return [
        p10_row(2021, "AA", AA, "D", 10, 5, 100),
        p10_row(2021, "AA", AA, "D", 20, 7, 150),
        p10_row(2021, "AA", AA, "I", 9000, 9000, 9000),
        p10_row(2021, "DL", DL, "D", None, 4, 80),
        p10_row(2021, "UA", "United Air Lines Inc.", "D", None, None, 60),
    ]


@pytest.fixture
def p10_folder(tmp_path):
    folder = tmp_path / "p10"
    for year in (2020, 2021):
        write_year(folder, P10_SCHEMA, year, p10_rows(year))
    return folder


def test_p10_sums_domestic_counts_and_derives_flight_crew(p10_folder):
    frame, rows_read = business_data.summarize_p10_carrier_years(
        [p10_folder], start_year=2021, end_year=2021, carriers=None
    )
    assert rows_read == len(p10_rows(2021))
    assert list(frame["carrier"]) == ["AA", "DL", "UA"]
    metrics = by_carrier(frame)
    aa = metrics.loc[("AA", 2021)]
    assert (aa["total_employees"], aa["pilots_copilots"], aa["other_flight_personnel"]) == (
        250,
        30,
        12,
    )
    assert aa["flight_crew_employees"] == 42
    dl = metrics.loc[("DL", 2021)]
    # A missing pilot count stays NaN; flight crew still adds what is present.
    assert pd.isna(dl["pilots_copilots"])
    assert dl["other_flight_personnel"] == 4
    assert dl["flight_crew_employees"] == 4
    ua = metrics.loc[("UA", 2021)]
    assert ua["total_employees"] == 60
    assert pd.isna(ua["flight_crew_employees"])


def test_p10_year_range_and_carrier_filter(p10_folder):
    both, _ = business_data.summarize_p10_carrier_years(
        [p10_folder], start_year=None, end_year=None, carriers=None
    )
    assert sorted(zip(both["carrier"], both["year"], strict=True)) == [
        ("AA", 2020),
        ("AA", 2021),
        ("DL", 2021),
        ("UA", 2021),
    ]
    only, _ = business_data.summarize_p10_carrier_years(
        [p10_folder], start_year=None, end_year=None, carriers={"DL"}
    )
    assert list(only["carrier"]) == ["DL"]


def test_p10_dtypes_follow_whether_a_count_has_a_null(p10_folder, tmp_path):
    frame, _ = business_data.summarize_p10_carrier_years(
        [p10_folder], start_year=2021, end_year=2021, carriers=None
    )
    assert dict(frame.dtypes.astype(str)) == {
        "carrier": "string",
        "carrier_name": "string",
        "year": "int64",
        "total_employees": "int64",
        "pilots_copilots": "float64",
        "other_flight_personnel": "float64",
        "flight_crew_employees": "float64",
    }
    complete = tmp_path / "p10_complete"
    write_year(complete, P10_SCHEMA, 2021, [p10_row(2021, "AA", AA, "D", 10, 5, 100)])
    frame, _ = business_data.summarize_p10_carrier_years(
        [complete], start_year=None, end_year=None, carriers=None
    )
    assert frame[["total_employees", "pilots_copilots", "other_flight_personnel"]].dtypes.astype(
        str
    ).tolist() == ["int64", "int64", "int64"]
    assert str(frame["flight_crew_employees"].dtype) == "int64"


def test_p10_without_a_manifest_returns_the_empty_frame(tmp_path):
    frame, rows_read = business_data.summarize_p10_carrier_years(
        [tmp_path / "nothing"], start_year=None, end_year=None, carriers=None
    )
    assert rows_read == 0
    assert len(frame) == 0
    assert list(frame.columns) == [
        "carrier",
        "carrier_name",
        "year",
        "total_employees",
        "pilots_copilots",
        "other_flight_personnel",
    ]


# ---------------------------------------------------------------------------- Form 41 B-43


def b43_row(year, carrier, name, tail, model, operating="Y", status="Operating"):
    return {
        "YEAR": year,
        "UNIQUE_CARRIER": carrier,
        "UNIQUE_CARRIER_NAME": name,
        "TAIL_NUMBER": tail,
        "MODEL": model,
        "OPERATING_STATUS": operating,
        "AIRCRAFT_STATUS": status,
    }


def b43_rows(year):
    if year == 2020:
        return [b43_row(2020, "AA", AA, "N900", "B737-800")]
    if year == 2022:
        # No recognised operating status in the file: the status filter is not applied.
        return [
            b43_row(2022, "AA", AA, "N1", "B737-800", operating=""),
            b43_row(2022, "AA", AA, "N2", "B737-700", operating="", status="Stored"),
        ]
    return [
        b43_row(2021, "AA", AA, "N1", "B737-800"),
        b43_row(2021, "AA", AA, "n1 ", "B737-800"),
        b43_row(2021, "AA", AA, "N2", "B737-700"),
        b43_row(2021, "AA", AA, "N3", "A321"),
        b43_row(2021, "AA", AA, "N4", "B737-800", operating="N"),
        b43_row(2021, "AA", AA, "N5", "B737-800", status="Retired"),
        b43_row(2021, "AA", AA, "  ", "B737-800"),
        b43_row(2021, "", "Nameless", "X1", "B737-800"),
        b43_row(2021, "DL", "", "D1", "A320-200"),
        b43_row(2021, "DL", "", "D2", "A320neo"),
        b43_row(2021, "DL", "", "D3", ""),
        b43_row(2021, "DL", "", "D4", ""),
    ]


@pytest.fixture
def b43_folder(tmp_path):
    folder = tmp_path / "b43"
    for year in (2020, 2021, 2022):
        write_year(folder, B43_SCHEMA, year, b43_rows(year))
    return folder


def test_b43_counts_operating_unique_tails_and_fleet_uniformity(b43_folder):
    frame, rows_read = business_data.summarize_b43_carrier_years(
        [b43_folder], start_year=2021, end_year=2021, carriers=None
    )
    assert rows_read == len(b43_rows(2021))
    assert list(frame["carrier"]) == ["AA", "DL"]
    assert list(frame["carrier_name"]) == [AA, DEFAULT_DL]
    metrics = by_carrier(frame)
    aa = metrics.loc[("AA", 2021)]
    # N1 (twice, different case), N2, N3 count; N4 is not operating, N5 is retired, blank tail out.
    assert aa["aircraft_count"] == 3
    assert aa["fleet_uniformity_pct"] == pytest.approx(200 / 3)
    dl = metrics.loc[("DL", 2021)]
    # A320 family: 2 tails; the two blank models form one family of 2; 4 aircraft.
    assert dl["aircraft_count"] == 4
    assert dl["fleet_uniformity_pct"] == pytest.approx(50.0)


def test_b43_year_range_status_fallback_and_carrier_filter(b43_folder):
    frame, _ = business_data.summarize_b43_carrier_years(
        [b43_folder], start_year=None, end_year=None, carriers={"AA"}
    )
    assert list(frame["year"]) == [2020, 2021, 2022]
    counts = by_carrier(frame)["aircraft_count"]
    # 2022 has no recognised operating status, so both tails count; stored status is removed.
    assert counts.to_dict() == {("AA", 2020): 1, ("AA", 2021): 3, ("AA", 2022): 1}
    later, _ = business_data.summarize_b43_carrier_years(
        [b43_folder], start_year=2022, end_year=None, carriers=None
    )
    assert list(later["year"]) == [2022]


def test_b43_dtypes(b43_folder):
    frame, _ = business_data.summarize_b43_carrier_years(
        [b43_folder], start_year=2021, end_year=2021, carriers=None
    )
    assert dict(frame.dtypes.astype(str)) == {
        "carrier": "string",
        "carrier_name": "string",
        "year": "int64",
        "aircraft_count": "int64",
        "fleet_uniformity_pct": "float64",
    }


def test_b43_without_a_manifest_returns_the_empty_frame(tmp_path):
    frame, rows_read = business_data.summarize_b43_carrier_years(
        [tmp_path / "nothing"], start_year=None, end_year=None, carriers=None
    )
    assert rows_read == 0
    assert len(frame) == 0
    assert list(frame.columns) == [
        "carrier",
        "carrier_name",
        "year",
        "aircraft_count",
        "fleet_uniformity_pct",
    ]


# ---------------------------------------------------------------------------------- CBD table

CBD_HEADER = (
    "carrier,carrier_name,year,airport,airport_rank,departures,distance_to_cbd_miles,notes,"
    "cbd_name,distance_method,source_url"
)


def cbd_line(carrier, year, airport, distance):
    shown = "" if distance is None else distance
    return f"{carrier},,{year},{airport},1.0,10.0,{shown},,,,"


@pytest.fixture
def cbd_folder(tmp_path):
    folder = tmp_path / "custom"
    folder.mkdir()
    rows = [
        cbd_line("AA", 2021, "DFW", 10),
        cbd_line("AA", 2021, " clt ", 20),
        cbd_line("AA", 2021, "PHX", 30),
        cbd_line("AA", 2021, "ORD", 40),
        cbd_line("AA", 2021, "MIA", 50),
        cbd_line("AA", 2022, "DFW", 1000),
        cbd_line("DL", 2021, "ATL", 5),
        cbd_line("DL", 2021, "DTW", 5),
        cbd_line("DL", 2021, "MSP", 5),
        cbd_line("DL", 2021, "SLC", 5),
        cbd_line("UA", 2021, "ORD", 1),
        cbd_line("UA", 2021, "DEN", 1),
        cbd_line("UA", 2021, "IAH", 1),
        cbd_line("UA", 2021, "EWR", 1),
        cbd_line("UA", 2021, "SFO", None),
    ]
    csv = folder / "airport_cbd_distances.csv"
    csv.write_text("\n".join([CBD_HEADER, *rows]) + "\n")
    ingest_custom(csv, folder)
    return folder


def top_airports_frame():
    rows = []
    for carrier, airports in {
        "AA": ["DFW", "CLT", "PHX", "ORD", "MIA"],
        "DL": ["ATL", "DTW", "MSP", "SLC", "LAX"],
        "UA": ["ORD", "DEN", "IAH", "EWR", "SFO"],
    }.items():
        rows += [
            {"carrier": carrier, "year": 2021, "airport": airport, "airport_rank": rank}
            for rank, airport in enumerate(airports, start=1)
        ]
    return pd.DataFrame(rows)


def test_cbd_distances_average_five_airports_and_blank_when_fewer_are_known(cbd_folder):
    frame = business_data.match_cbd_distances(cbd_folder, top_airports_frame())
    assert list(frame.columns) == ["carrier", "year", "average_top5_airport_cbd_distance_miles"]
    values = by_carrier(frame)["average_top5_airport_cbd_distance_miles"]
    # AA matches " clt " after cleaning and ignores its 2022 row; DL lacks LAX; UA's SFO is blank.
    assert values.loc[("AA", 2021)] == 30.0
    assert pd.isna(values.loc[("DL", 2021)])
    assert pd.isna(values.loc[("UA", 2021)])
    assert len(frame) == 3


def test_cbd_distances_dtypes(cbd_folder):
    frame = business_data.match_cbd_distances(cbd_folder, top_airports_frame())
    assert dict(frame.dtypes.astype(str)) == {
        "carrier": "object",
        "year": "int64",
        "average_top5_airport_cbd_distance_miles": "float64",
    }


def test_cbd_distances_ignore_a_row_with_a_blank_year_and_keep_year_integer(cbd_folder):
    csv = cbd_folder / "airport_cbd_distances.csv"
    csv.write_text(csv.read_text() + cbd_line("AA", "", "SEA", 99) + "\n")
    ingest_custom(csv, cbd_folder)
    frame = business_data.match_cbd_distances(cbd_folder, top_airports_frame())
    assert str(frame["year"].dtype) == "int64"
    assert frame["year"].tolist() == [2021, 2021, 2021]
    assert str(frame["average_top5_airport_cbd_distance_miles"].dtype) == "float64"


def test_cbd_distances_empty_frame_columns_are_object(tmp_path):
    frame = business_data.match_cbd_distances(None, top_airports_frame())
    assert dict(frame.dtypes.astype(str)) == {
        "carrier": "object",
        "year": "object",
        "average_top5_airport_cbd_distance_miles": "object",
    }


def test_cbd_distances_return_the_empty_frame_without_a_recorded_table(tmp_path, cbd_folder):
    for folder in (None, tmp_path / "nothing", tmp_path / "p12_like"):
        frame = business_data.match_cbd_distances(folder, top_airports_frame())
        assert len(frame) == 0
        assert list(frame.columns) == ["carrier", "year", "average_top5_airport_cbd_distance_miles"]
    other = tmp_path / "other"
    write_year(other, P12_SCHEMA, 2021, [money_row("AA", AA, "D", 1, 2021)])
    assert len(business_data.match_cbd_distances(other, top_airports_frame())) == 0


def test_cbd_distances_let_a_stale_or_missing_csv_error_through(cbd_folder):
    csv = cbd_folder / "airport_cbd_distances.csv"
    csv.write_text(csv.read_text() + cbd_line("AA", 2021, "SEA", 99) + "\n")
    with pytest.raises(ValueError, match="changed since it was ingested; run airline_research"):
        business_data.match_cbd_distances(cbd_folder, top_airports_frame())
    csv.unlink()
    with pytest.raises(ValueError, match="airport_cbd_distances.csv is missing; restore it"):
        business_data.match_cbd_distances(cbd_folder, top_airports_frame())


# ------------------------------------------------------------------- options and the command line


def test_options_and_parser_use_the_new_folders_and_cbd_folder_flag():
    defaults = BusinessModelOptions()
    assert defaults.p12 == ("data/raw/p12",)
    assert defaults.p6 == ("data/raw/p6",)
    assert defaults.p10 == ("data/raw/p10",)
    assert defaults.b43 == ("data/raw/b43",)
    assert str(defaults.cbd_folder) == "data/raw/custom"

    args = cli.build_parser().parse_args([])
    assert (args.p12, args.p6, args.p10, args.b43) == (
        ["data/raw/p12"],
        ["data/raw/p6"],
        ["data/raw/p10"],
        ["data/raw/b43"],
    )
    assert str(args.cbd_folder) == "data/raw/custom"
    assert str(cli.business_model_options_from_namespace(args).cbd_folder) == "data/raw/custom"
    chosen = cli.build_parser().parse_args(["--cbd-folder", "somewhere"])
    assert str(cli.business_model_options_from_namespace(chosen).cbd_folder) == "somewhere"
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--cbd-distances", "old.csv"])


def test_file_count_is_the_number_of_recorded_periods_across_folders(
    p12_folder, p10_folder, tmp_path
):
    assert cli._file_count([str(p12_folder), str(p10_folder), str(tmp_path / "nothing")]) == 5
    assert cli._file_count(None) == 0
