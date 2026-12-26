from itertools import product

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.thesis_construction import build_joined_rows
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.t100_mark import T100_MARK_SCHEMA

COLUMNS = (
    "year quarter origin dest carrier log_average_fare route_revenue db1b_passengers "
    "flight_segments t100_passengers distance freight mail"
).split()
QUARTERS = [(2021, 4), *product([2022, 2023], [1, 2, 3, 4])]


def ticket(year, quarter, origin="ALB", dest="DEN", carrier="F9", **values):
    return {
        "Year": year,
        "Quarter": quarter,
        "Origin": origin,
        "Dest": dest,
        "RPCarrier": carrier,
        # The join is on the reporting carrier, not the ticketing one.
        "TkCarrier": "XX",
        "BulkFare": 0.0,
        "Passengers": 1.0,
        "MktFare": 100.0,
        "MktCoupons": 1,
        **values,
    }


def segment(year, quarter, origin="ALB", dest="DEN", carrier="F9", **values):
    return {
        "YEAR": year,
        "QUARTER": quarter,
        "MONTH": 3 * quarter,
        "ORIGIN": origin,
        "DEST": dest,
        "UNIQUE_CARRIER": carrier,
        "CARRIER": "XX",
        "CLASS": "F",
        "PASSENGERS": 10.0,
        "DISTANCE": 1610.0,
        "FREIGHT": 2.0,
        "MAIL": 1.0,
        **values,
    }


def save(folder, period, schema, rows):
    folder.mkdir(parents=True, exist_ok=True)
    staged = folder / f".{period}.stage"
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), staged)
    record_period(folder, period, staged, rows=len(rows), url="synthetic", downloaded_at="-")


def build(raw, tickets, segments):
    """Save the rows under every period the builder reads, then run it."""
    for year, quarter in QUARTERS:
        rows = [row for row in tickets if (row["Year"], row["Quarter"]) == (year, quarter)]
        save(raw / "db1b", f"{year}Q{quarter}", DB1B_SCHEMA, rows)
    for year in (2021, 2022, 2023):
        rows = [row for row in segments if row["YEAR"] == year]
        save(raw / "t100_mark", str(year), T100_MARK_SCHEMA, rows)
    return build_joined_rows(raw)


def test_fare_is_total_paid_over_tickets_without_bulk_fares(tmp_path):
    result = build(
        tmp_path,
        [
            ticket(2022, 3, MktFare=100.0, Passengers=3.0, MktCoupons=1),
            ticket(2022, 3, MktFare=300.0, Passengers=1.0, MktCoupons=2),
            ticket(2022, 3, MktFare=9999.0, Passengers=50.0, MktCoupons=4, BulkFare=1.0),
        ],
        [segment(2022, 3)],
    )

    assert list(result.columns) == COLUMNS
    [row] = result.to_dict("records")
    assert row["log_average_fare"] == pytest.approx(np.log(150.0))
    assert row["route_revenue"] == 600.0
    assert row["db1b_passengers"] == 4.0
    assert row["flight_segments"] == 1.5


def test_zero_fare_is_clipped_before_the_log(tmp_path):
    result = build(tmp_path, [ticket(2022, 3, MktFare=0.0)], [segment(2022, 3)])

    assert result["log_average_fare"].tolist() == pytest.approx([np.log(1e-10)])


def test_traffic_is_summed_over_every_month_and_class(tmp_path):
    result = build(
        tmp_path,
        [ticket(2022, 3)],
        [
            segment(2022, 3, MONTH=7),
            segment(2022, 3, MONTH=8),
            segment(2022, 3, MONTH=8, CLASS="L", PASSENGERS=0.0),
        ],
    )

    [row] = result.to_dict("records")
    assert row["t100_passengers"] == 20.0
    assert row["distance"] == 4830.0
    assert row["freight"] == 6.0
    assert row["mail"] == 3.0


def test_keeps_only_keys_found_in_both_sources(tmp_path):
    result = build(
        tmp_path,
        [ticket(2022, 3), ticket(2022, 3, carrier="UA"), ticket(2022, 4)],
        [segment(2022, 3), segment(2022, 3, carrier="DL"), segment(2023, 1)],
    )

    assert result[["year", "quarter", "carrier"]].values.tolist() == [[2022, 3, "F9"]]


def test_keeps_only_routes_among_the_four_airports_touching_alb_or_syr(tmp_path):
    kept = [("ALB", "DEN"), ("ALB", "SYR"), ("DEN", "ALB"), ("MCO", "SYR")]
    dropped = [("DEN", "MCO"), ("MCO", "DEN"), ("ALB", "BOS"), ("BOS", "SYR")]

    result = build(
        tmp_path,
        [ticket(2022, 3, origin, dest) for origin, dest in kept + dropped],
        [segment(2022, 3, origin, dest) for origin, dest in kept + dropped],
    )

    assert list(zip(result["origin"], result["dest"], strict=True)) == kept


def test_covers_the_nine_quarters_and_nothing_outside(tmp_path):
    outside = [(2021, 3), (2024, 1)]
    save(tmp_path / "db1b", "2021Q3", DB1B_SCHEMA, [ticket(2021, 3)])
    save(tmp_path / "db1b", "2024Q1", DB1B_SCHEMA, [ticket(2024, 1)])

    result = build(
        tmp_path,
        [ticket(year, quarter) for year, quarter in QUARTERS],
        [segment(year, quarter) for year, quarter in QUARTERS + outside],
    )

    assert list(zip(result["year"], result["quarter"], strict=True)) == QUARTERS


def test_hands_over_each_quarters_non_bulk_tickets_of_every_route(tmp_path):
    seen = []
    build(
        tmp_path,
        [ticket(2022, 3, "BOS", "LAX"), ticket(2022, 3, BulkFare=1.0), ticket(2022, 3)],
        [segment(2022, 3)],
    )

    build_joined_rows(tmp_path, on_tickets=seen.append)

    assert len(seen) == len(QUARTERS)
    handed = [pair for frame in seen for pair in zip(frame["origin"], frame["dest"], strict=True)]
    assert handed == [("BOS", "LAX"), ("ALB", "DEN")]
