"""The thesis topic writes the model table and the quarterly passenger totals."""

from itertools import product

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.output import read_table
from airline_research.cleaning.run_all import CleaningError, run_all
from airline_research.cleaning.thesis_construction import run_thesis_construction
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.gdp import GDP_SCHEMA
from airline_research.ingestion.jet_fuel import JET_FUEL_SCHEMA
from airline_research.ingestion.t100_mark import T100_MARK_SCHEMA

QUARTERS = [(2021, 4), *product([2022, 2023], [1, 2, 3, 4])]
GDP_DATES = list(pd.date_range("2021-07-01", "2023-10-01", freq="QS"))
FUEL_DATES = list(pd.date_range("2021-10-01", "2023-12-01", freq="MS"))


def save(folder, period, schema, rows):
    folder.mkdir(parents=True, exist_ok=True)
    staged = folder / f".{period}.stage"
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), staged)
    record_period(folder, period, staged, rows=len(rows), url="synthetic", downloaded_at="-")


def ticket(year, quarter, origin, dest, carrier="F9", passengers=1.0, bulk=0.0):
    return {
        "Year": year,
        "Quarter": quarter,
        "Origin": origin,
        "Dest": dest,
        "RPCarrier": carrier,
        "BulkFare": bulk,
        "Passengers": passengers,
        "MktFare": 100.0,
        "MktCoupons": 1,
    }


def segment(year, quarter, origin, dest, carrier="F9"):
    return {
        "YEAR": year,
        "QUARTER": quarter,
        "ORIGIN": origin,
        "DEST": dest,
        "UNIQUE_CARRIER": carrier,
        "PASSENGERS": 9.0,
        "DISTANCE": 1610.0,
        "FREIGHT": 2.0,
        "MAIL": 1.0,
    }


def write_sources(raw, *, gdp_dates=GDP_DATES, fuel_dates=FUEL_DATES):
    """Save made-up sources: two thesis routes and one other route in every quarter."""
    for year, quarter in QUARTERS:
        tickets = [
            ticket(year, quarter, "ALB", "DEN", passengers=2.0),
            ticket(year, quarter, "MCO", "SYR", "DL", passengers=3.0),
            ticket(year, quarter, "BOS", "LAX", passengers=10.0),
            ticket(year, quarter, "ALB", "SYR", passengers=5.0),
            ticket(year, quarter, "ALB", "DEN", passengers=100.0, bulk=1.0),
        ]
        save(raw / "db1b", f"{year}Q{quarter}", DB1B_SCHEMA, tickets)
    for year in (2021, 2022, 2023):
        segments = [
            segment(year, quarter, origin, dest, carrier)
            for when, quarter in QUARTERS
            if when == year
            for origin, dest, carrier in [
                ("ALB", "DEN", "F9"),
                ("MCO", "SYR", "DL"),
                ("BOS", "LAX", "DL"),
            ]
        ]
        save(raw / "t100_mark", str(year), T100_MARK_SCHEMA, segments)
    # Each quarter's GDP is 1% above the one before.
    levels = [
        {"observation_date": date, "gdp": 1000.0 * 1.01**index}
        for index, date in enumerate(gdp_dates)
    ]
    save(raw / "gdp", "gdp", GDP_SCHEMA, levels)
    prices = [
        {"observation_date": date, "jet_fuel_price": float(date.month)} for date in fuel_dates
    ]
    save(raw / "jet_fuel", "jet_fuel", JET_FUEL_SCHEMA, prices)


@pytest.fixture
def tables(tmp_path):
    write_sources(tmp_path / "raw")
    run_all("thesis_construction", raw_folder=tmp_path / "raw", base_dir=tmp_path / "cleaned")
    return {
        name: read_table("thesis_construction", name, base_dir=tmp_path / "cleaned")
        for name in ("route_carrier_quarters", "passengers_by_quarter")
    }


def test_table_has_every_variable_once_per_route_carrier_quarter(tables):
    rows = tables["route_carrier_quarters"]

    assert (
        list(rows.columns)
        == (
            "year quarter origin dest carrier log_average_fare treatment post treatment_post "
            "log_passengers supply_passengers distance gdp_growth jet_fuel_price route_revenue "
            "db1b_passengers flight_segments low_cost_carrier freight mail"
        ).split()
    )
    assert len(rows) == 2 * len(QUARTERS)
    assert not rows.duplicated(["year", "quarter", "origin", "dest", "carrier"]).any()
    assert not rows.isna().any().any()
    first = rows.iloc[0]
    assert (first["origin"], first["dest"], first["carrier"]) == ("ALB", "DEN", "F9")
    assert first["supply_passengers"] == 9.0
    assert first["log_passengers"] == pytest.approx(np.log(10.0))
    assert first["log_average_fare"] == pytest.approx(np.log(100.0))
    assert first["distance"] == 1610.0


def test_exit_flag_starts_in_2022q4_and_treats_only_alb_routes(tables):
    rows = tables["route_carrier_quarters"].set_index(["year", "quarter", "origin"])
    flags = ["treatment", "post", "treatment_post", "low_cost_carrier"]

    assert rows.loc[(2022, 3, "ALB"), flags].tolist() == [1, 0, 0, 1]
    assert rows.loc[(2022, 4, "ALB"), flags].tolist() == [1, 1, 1, 1]
    assert rows.loc[(2022, 4, "MCO"), flags].tolist() == [0, 1, 0, 0]
    assert rows.loc[(2023, 1, "ALB"), "post"] == 1


def test_macro_values_are_joined_by_quarter(tables):
    rows = tables["route_carrier_quarters"]

    assert rows["gdp_growth"].tolist() == pytest.approx([0.01] * len(rows))
    by_quarter = rows.groupby(["year", "quarter"])["jet_fuel_price"].first()
    assert by_quarter.loc[(2021, 4)] == 11.0
    assert by_quarter.loc[(2022, 1)] == 2.0


def test_airports_total_sample_db1b_rows_and_national_totals_all_t100_rows(tables):
    totals = tables["passengers_by_quarter"]

    assert list(totals.columns) == ["year", "quarter", "group", "passengers"]
    assert len(totals) == 3 * len(QUARTERS)
    first = totals[(totals["year"] == 2021) & (totals["quarter"] == 4)]
    assert dict(zip(first["group"], first["passengers"], strict=True)) == {
        "ALB": 2.0,
        "SYR": 3.0,
        "National": 27.0,
    }


@pytest.mark.parametrize(
    ("gaps", "named"),
    [
        ({"gdp_dates": GDP_DATES[1:]}, "2021Q3"),
        ({"gdp_dates": GDP_DATES[:4] + GDP_DATES[5:]}, "2022Q3"),
        ({"fuel_dates": FUEL_DATES[:-3]}, "2023-10"),
        ({"fuel_dates": FUEL_DATES[:4] + FUEL_DATES[5:]}, "2022-02"),
    ],
)
def test_a_missing_gdp_or_fuel_period_stops_the_run_and_writes_nothing(tmp_path, gaps, named):
    write_sources(tmp_path / "raw", **gaps)

    with pytest.raises(CleaningError, match=named):
        run_all("thesis_construction", raw_folder=tmp_path / "raw", base_dir=tmp_path / "cleaned")

    assert not (tmp_path / "cleaned").exists()


def test_leaving_out_the_raw_folder_raises_a_type_error_naming_it(tmp_path):
    with pytest.raises(TypeError, match="raw_folder"):
        run_thesis_construction(base_dir=tmp_path / "out")
