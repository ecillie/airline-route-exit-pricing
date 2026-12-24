"""Cleaning then the model run finds the events the route_exits command finds in raw data."""

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.route_exits import run_route_exits
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.on_time import ON_TIME_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.models.route_exits import CarrierLevel, run, run_exit_model
from airline_research.route_exits.domain import MonthlyExitOptions
from airline_research.route_exits.use_cases import run_monthly_exit_analysis
from airline_research.util.parquet_tables import read_table

MONTHS = pd.period_range("2018-01", "2020-12", freq="M")

# (marketing carrier, operator, origin, destination, months flown, flights a month)
SERVICE = (
    # Leaves and returns in March 2020, while DL stays on the route.
    ("AA", "MQ", "AUS", "BOS", [*MONTHS[:12], *MONTHS[26:28]], 1),
    ("DL", "DL", "BOS", "AUS", [*MONTHS], 2),
    # Leaves for good with no competitor. ZZ has no name anywhere, so it stays missing.
    ("ZZ", "OO", "DEN", "SLC", [*MONTHS[:12]], 3),
    # Too few months before leaving to count unless that threshold is lowered.
    ("UA", "OO", "ORD", "ATL", [*MONTHS[6:12]], 2),
    ("WN", "WN", "DAL", "HOU", [*MONTHS], 1),
)
NAMES = {"AA": "American Airlines", "DL": "Delta Air Lines", "UA": "United Airlines", "WN": "SW"}
CITIES = {"AUS": "Austin, TX", "BOS": "Boston, MA", "DEN": "Denver, CO"}


def write_periods(folder, schema, periods):
    folder.mkdir(parents=True)
    for period, rows in periods.items():
        table = pa.table(
            {f.name: pa.array([row.get(f.name) for row in rows], type=f.type) for f in schema},
            schema=schema,
        )
        staged = folder / f".{period}.stage"
        pq.write_table(table, staged)
        record_period(
            folder, period, staged, rows=len(rows), url="synthetic", downloaded_at="2024-01-01"
        )
    return folder


def write_raw(raw):
    """Write the same synthetic service as T-100 segments and On-Time flights."""
    years, months = {}, {}
    for carrier, operator, origin, destination, flown, flights in SERVICE:
        for month in flown:
            years.setdefault(str(month.year), []).append(
                {
                    "YEAR": month.year,
                    "MONTH": month.month,
                    "CLASS": "F",
                    "ORIGIN": origin,
                    "DEST": destination,
                    "ORIGIN_CITY_NAME": CITIES.get(origin),
                    "DEST_CITY_NAME": CITIES.get(destination),
                    "UNIQUE_CARRIER": carrier,
                    "UNIQUE_CARRIER_NAME": NAMES.get(carrier),
                    "DEPARTURES_PERFORMED": float(flights),
                    "SEATS": 100.0 * flights,
                    "PASSENGERS": 80.0 * flights,
                }
            )
            flight = {
                "YEAR": month.year,
                "MONTH": month.month,
                "ORIGIN": origin,
                "DEST": destination,
                "MKT_UNIQUE_CARRIER": carrier,
                "OP_UNIQUE_CARRIER": operator,
                "CANCELLED": 0.0,
            }
            months.setdefault(str(month), []).extend([flight] * flights)
    t100 = write_periods(raw / "t100", T100_SCHEMA, years)
    on_time = write_periods(raw / "on_time", ON_TIME_SCHEMA, months)
    return t100, on_time


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    root = tmp_path_factory.mktemp("sample")
    t100, on_time = write_raw(root / "raw")
    cleaned = root / "cleaned"
    run_route_exits(t100_folders=(t100,), marketing_folder=on_time, base_dir=cleaned)
    return t100, on_time, cleaned


def command_events(sample, **settings):
    t100, on_time, _ = sample
    events, _ = run_monthly_exit_analysis(
        MonthlyExitOptions(t100=(t100,), marketing_data=on_time, **settings)
    )
    return events


def model_events(sample, out, **settings):
    level = settings.get("carrier_level", CarrierLevel.MARKETING)
    name = f"exit_events_{level}"

    paths = run_exit_model(cleaned_base_dir=sample[2], base_dir=out, **settings)

    assert paths == {name: out / "route_exits" / f"{name}.parquet"}
    return read_table("route_exits", name, base_dir=out)


def assert_same_events(actual, expected):
    pd.testing.assert_frame_equal(actual, expected, check_exact=True, check_index_type=True)
    # assert_frame_equal treats 1 and 1.0, or None, NaN and pd.NA, as equal in object columns.
    pd.testing.assert_frame_equal(actual.map(type), expected.map(type))


@pytest.mark.parametrize("level", list(CarrierLevel))
def test_default_events_match_the_command_and_read_back(sample, tmp_path, monkeypatch, level):
    written = []

    def capture(frame, *args, **kwargs):
        written.append(frame)
        return write_table(frame, *args, **kwargs)

    write_table = run.write_table
    monkeypatch.setattr(run, "write_table", capture)

    events = model_events(sample, tmp_path, carrier_level=level)

    assert_same_events(events, command_events(sample, carrier_level=level))
    assert_same_events(events, written[0])
    assert list(zip(events["carrier"], events["exit_status"], strict=True)) == [
        ("AA", "returned_after_at_least_one_year"),
        ("ZZ", "not_returned_by_sample_end"),
    ]


@pytest.mark.parametrize("level", list(CarrierLevel))
def test_level_given_as_a_string_matches_the_member(sample, tmp_path, level):
    events = model_events(sample, tmp_path / "string", carrier_level=level.value)

    assert_same_events(events, model_events(sample, tmp_path / "member", carrier_level=level))


def test_unknown_level_reads_and_writes_nothing(tmp_path):
    with pytest.raises(ValueError, match="regional"):
        run_exit_model(
            carrier_level="regional",
            cleaned_base_dir=tmp_path / "cleaned",
            base_dir=tmp_path / "out",
        )

    assert not (tmp_path / "out").exists()


def test_defaults_are_marketing_carriers_under_the_data_folders(sample, tmp_path, monkeypatch):
    monkeypatch.setattr(run, "cleaned_dir", lambda: sample[2])
    monkeypatch.setattr(run, "models_dir", lambda: tmp_path)

    paths = run_exit_model()

    assert paths == {
        "exit_events_marketing": tmp_path / "route_exits" / "exit_events_marketing.parquet"
    }
    assert_same_events(
        read_table("route_exits", "exit_events_marketing", base_dir=tmp_path),
        command_events(sample),
    )


@pytest.mark.parametrize(
    "settings",
    [
        {"min_absence_months": 15},
        {"min_active_months_before_exit": 6},
        {"min_performed_flights_before_exit": 13},
        {"require_competing_airline_at_exit": True},
        {"min_performed_flights_before_exit": 1000},
    ],
)
def test_changed_thresholds_match_the_command(sample, tmp_path, settings):
    events = model_events(sample, tmp_path, **settings)

    assert_same_events(events, command_events(sample, **settings))
    assert list(events["carrier"]) != list(command_events(sample)["carrier"])


@pytest.mark.parametrize(
    ("level", "missing"),
    [
        (CarrierLevel.MARKETING, "marketing_monthly_routes"),
        (CarrierLevel.MARKETING, "marketing_operator_detail"),
        (CarrierLevel.OPERATOR, "operator_monthly_routes"),
    ],
)
def test_missing_cleaned_table_names_the_file_and_command(sample, tmp_path, level, missing):
    cleaned = tmp_path / "cleaned"
    (cleaned / "route_exits").mkdir(parents=True)
    for source in (sample[2] / "route_exits").glob("*.parquet"):
        if source.stem != missing:
            (cleaned / "route_exits" / source.name).write_bytes(source.read_bytes())

    with pytest.raises(FileNotFoundError) as error:
        run_exit_model(carrier_level=level, cleaned_base_dir=cleaned, base_dir=tmp_path / "out")

    assert str(cleaned / "route_exits" / f"{missing}.parquet") in str(error.value)
    assert "python -m airline_research.cleaning.run_all --only route_exits" in str(error.value)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "settings",
    [
        {"min_absence_months": 0},
        {"min_active_months_before_exit": 0},
        {"min_active_months_before_exit": 13},
        {"min_performed_flights_before_exit": -1},
    ],
)
def test_threshold_the_command_rejects_writes_nothing(sample, tmp_path, settings):
    with pytest.raises(ValueError):
        command_events(sample, **settings)
    with pytest.raises(ValueError, match=next(iter(settings))):
        run_exit_model(cleaned_base_dir=sample[2], base_dir=tmp_path / "out", **settings)

    assert not (tmp_path / "out").exists()
