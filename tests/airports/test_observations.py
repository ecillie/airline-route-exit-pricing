import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.airports import observations, source_service
from airline_research.airports.observations import (
    DB1B_COLUMNS,
    T100_COLUMNS,
    collect_observed_airports,
)
from airline_research.airports.source_service import AirportSource, discover_airport_sources
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.db1b.schema import DB1B_SCHEMA
from airline_research.ingestion.t100.schema import T100_SCHEMA


def write_period(folder, period, schema, rows):
    """Record one period Parquet file written through the real schema."""
    table = pa.table(
        {
            field.name: pa.array([row.get(field.name) for row in rows], type=field.type)
            for field in schema
        },
        schema=schema,
    )
    staged = folder.parent / f"staged-{folder.name}-{period}.parquet"
    pq.write_table(table, staged)
    record_period(folder, period, staged, rows=len(rows), url="synthetic", downloaded_at="now")


def t100_row(origin, dest, year=2021, **extra):
    row = {
        "YEAR": year,
        "ORIGIN": origin[0],
        "ORIGIN_AIRPORT_ID": origin[1],
        "ORIGIN_AIRPORT_SEQ_ID": origin[1] * 100 + 6,
        "ORIGIN_CITY_MARKET_ID": origin[1] + 1000,
        "ORIGIN_CITY_NAME": origin[2],
        "ORIGIN_STATE_ABR": origin[3],
        "DEST": dest[0],
        "DEST_AIRPORT_ID": dest[1],
        "DEST_AIRPORT_SEQ_ID": dest[1] * 100 + 6,
        "DEST_CITY_MARKET_ID": dest[1] + 1000,
        "DEST_CITY_NAME": dest[2],
        "DEST_STATE_ABR": dest[3],
    }
    return row | extra


def db1b_row(origin, dest, year=2022, **extra):
    row = {
        "Year": year,
        "Origin": origin[0],
        "OriginAirportID": origin[1],
        "OriginAirportSeqID": origin[1] * 100 + 6,
        "OriginCityMarketID": origin[1] + 1000,
        "OriginState": origin[2],
        "OriginCountry": origin[3],
        "Dest": dest[0],
        "DestAirportID": dest[1],
        "DestAirportSeqID": dest[1] * 100 + 6,
        "DestCityMarketID": dest[1] + 1000,
        "DestState": dest[2],
        "DestCountry": dest[3],
    }
    return row | extra


DFW = ("DFW", 11298, "Dallas/Fort Worth, TX", "TX")
LAX = ("LAX", 12892, "Los Angeles, CA", "CA")
SJU = ("SJU", 14843, "San Juan, PR", "PR")
DB_DFW = ("DFW", 11298, "TX", "United States")
DB_JFK = ("JFK", 12478, "NY", "United States")
DB_LHR = ("LHR", 14888, "", "United Kingdom")


@pytest.fixture
def inputs(tmp_path):
    t100 = tmp_path / "t100"
    db1b = tmp_path / "db1b"
    write_period(
        t100,
        "2021",
        T100_SCHEMA,
        [t100_row(DFW, LAX), t100_row(DFW, LAX), t100_row(LAX, SJU)],
    )
    write_period(db1b, "2022Q1", DB1B_SCHEMA, [db1b_row(DB_DFW, DB_JFK), db1b_row(DB_JFK, DB_DFW)])
    write_period(db1b, "2022Q2", DB1B_SCHEMA, [db1b_row(DB_DFW, DB_LHR, year=2022)])
    return t100, db1b


def test_discover_labels_each_folder_by_name_and_lists_manifest_periods(inputs, tmp_path):
    t100, db1b = inputs
    renamed = tmp_path / "DB1B-upper" / "DB1B"
    renamed.parent.mkdir()
    write_period(renamed, "2023Q4", DB1B_SCHEMA, [db1b_row(DB_DFW, DB_JFK)])

    sources = discover_airport_sources([t100, db1b, renamed])

    assert sources == [
        AirportSource("t100", t100, ("2021",)),
        AirportSource("db1b", db1b, ("2022Q1", "2022Q2")),
        AirportSource("db1b", renamed, ("2023Q4",)),
    ]


def test_discover_names_a_missing_folder(tmp_path):
    with pytest.raises(FileNotFoundError, match=str(tmp_path / "t100")):
        discover_airport_sources([tmp_path / "t100"])


def test_discover_names_a_folder_with_an_empty_manifest(tmp_path):
    folder = tmp_path / "db1b"
    folder.mkdir()
    (folder / "manifest.json").write_text('{"periods": {}}')
    with pytest.raises(FileNotFoundError, match=str(folder)):
        discover_airport_sources([folder])


def test_discover_does_not_skip_an_empty_folder_among_good_ones(inputs, tmp_path):
    t100, _ = inputs
    empty = tmp_path / "other" / "db1b"
    empty.mkdir(parents=True)
    with pytest.raises(FileNotFoundError, match=str(empty)):
        discover_airport_sources([t100, empty])


def test_discover_rejects_other_folder_names_with_the_supported_ones(tmp_path):
    folder = tmp_path / "on_time"
    folder.mkdir()
    with pytest.raises(ValueError, match=r"on_time.*t100 or db1b"):
        discover_airport_sources([folder])


def test_each_source_asks_for_exactly_these_columns_and_all_exist_in_its_schema():
    assert set(T100_COLUMNS) == {
        "YEAR",
        "ORIGIN",
        "ORIGIN_AIRPORT_ID",
        "ORIGIN_AIRPORT_SEQ_ID",
        "ORIGIN_CITY_MARKET_ID",
        "ORIGIN_CITY_NAME",
        "ORIGIN_STATE_ABR",
        "DEST",
        "DEST_AIRPORT_ID",
        "DEST_AIRPORT_SEQ_ID",
        "DEST_CITY_MARKET_ID",
        "DEST_CITY_NAME",
        "DEST_STATE_ABR",
    }
    assert set(DB1B_COLUMNS) == {
        "Year",
        "Origin",
        "OriginAirportID",
        "OriginAirportSeqID",
        "OriginCityMarketID",
        "OriginState",
        "OriginCountry",
        "Dest",
        "DestAirportID",
        "DestAirportSeqID",
        "DestCityMarketID",
        "DestState",
        "DestCountry",
    }
    assert len(T100_COLUMNS) == len(set(T100_COLUMNS))
    assert len(DB1B_COLUMNS) == len(set(DB1B_COLUMNS))
    assert set(T100_COLUMNS) <= set(T100_SCHEMA.names)
    assert set(DB1B_COLUMNS) <= set(DB1B_SCHEMA.names)


def test_collect_reads_each_period_once_with_its_source_columns(inputs, monkeypatch):
    calls = []

    def spy(read, label):
        def wrapped(folder, periods, columns):
            calls.append((label, tuple(periods), tuple(columns)))
            return read(folder, periods, columns)

        return wrapped

    monkeypatch.setattr(
        observations,
        "SOURCE_READERS",
        {
            label: (spy(read, label), columns)
            for label, (read, columns) in observations.SOURCE_READERS.items()
        },
    )

    collect_observed_airports(discover_airport_sources(list(inputs)), chunksize=10)

    assert calls == [
        ("t100", ("2021",), T100_COLUMNS),
        ("db1b", ("2022Q1",), DB1B_COLUMNS),
        ("db1b", ("2022Q2",), DB1B_COLUMNS),
    ]


def test_collect_brings_t100_identity_columns_and_counts_repeated_endpoints(inputs):
    t100, _ = inputs
    observed, rows = collect_observed_airports(
        [AirportSource("t100", t100, ("2021",))], chunksize=2
    )

    assert rows == 3
    dfw = observed[observed["input_airport_code"] == "DFW"]
    assert dfw["source_record_count"].sum() == 2
    assert set(dfw["input_airport_id"]) == {11298}
    assert set(dfw["input_airport_seq_id"]) == {1129806}
    assert set(dfw["input_city_market_id"]) == {12298}
    assert set(dfw["input_city_name"]) == {"DALLAS/FORT WORTH, TX"}
    assert set(dfw["input_state_code"]) == {"TX"}
    assert set(dfw["year"]) == {2021}
    assert set(observed["source_dataset"]) == {"t100"}
    assert dfw["input_country_code"].isna().all()
    assert observed["source_record_count"].sum() == 6
    assert set(observed["source_file"]) == {
        "/Volumes/workspace/raw/bts/t100/period=2021/data.parquet"
    }


def test_collect_brings_db1b_camelcase_ids_and_country_into_the_observed_frame(inputs):
    _, db1b = inputs
    observed, rows = collect_observed_airports(
        [AirportSource("db1b", db1b, ("2022Q1", "2022Q2"))], chunksize=1
    )

    assert rows == 3
    assert set(observed["source_dataset"]) == {"db1b"}
    assert set(observed["year"]) == {2022}
    assert observed["source_record_count"].sum() == 6
    dfw = observed[observed["input_airport_code"] == "DFW"]
    assert dfw["source_record_count"].sum() == 3
    assert observed["input_airport_id"].notna().all()
    assert observed["input_airport_seq_id"].notna().all()
    assert observed["input_city_market_id"].notna().all()
    assert set(dfw["input_airport_id"]) == {11298}
    assert set(dfw["input_airport_seq_id"]) == {1129806}
    assert set(dfw["input_city_market_id"]) == {12298}
    assert set(dfw["input_state_code"]) == {"TX"}
    assert set(dfw["input_country_code"]) == {"UNITED STATES"}
    assert observed["input_city_name"].isna().all()
    assert set(observed["source_file"]) == {
        "/Volumes/workspace/raw/bts/db1b/period=2022Q1/data.parquet",
        "/Volumes/workspace/raw/bts/db1b/period=2022Q2/data.parquet",
    }


def test_collect_gives_identical_records_for_the_same_data_in_two_local_folders(tmp_path):
    results = []
    for parent in ("first", "second"):
        folder = tmp_path / parent / "t100"
        folder.parent.mkdir()
        write_period(folder, "2021", T100_SCHEMA, [t100_row(DFW, LAX), t100_row(LAX, SJU)])
        results.append(
            collect_observed_airports([AirportSource("t100", folder, ("2021",))], chunksize=10)
        )

    (first, first_rows), (second, second_rows) = results
    assert first_rows == second_rows
    pd.testing.assert_frame_equal(first, second)


def test_collect_treats_empty_strings_as_missing_and_keeps_rows_with_an_id(inputs):
    _, db1b = inputs
    observed, _ = collect_observed_airports(
        [AirportSource("db1b", db1b, ("2022Q2",))], chunksize=10
    )
    lhr = observed[observed["input_airport_code"] == "LHR"]

    assert len(lhr) == 1
    assert pd.isna(lhr["input_state_code"].iloc[0])
    assert lhr["input_country_code"].iloc[0] == "UNITED KINGDOM"


def test_collect_drops_rows_with_neither_a_valid_code_nor_an_id(tmp_path):
    folder = tmp_path / "t100"
    blank = t100_row(("", 0, "", ""), ("", 0, "", ""))
    blank["ORIGIN_AIRPORT_ID"] = None
    blank["DEST_AIRPORT_ID"] = None
    write_period(folder, "2021", T100_SCHEMA, [blank, t100_row(DFW, LAX)])

    observed, rows = collect_observed_airports(
        [AirportSource("t100", folder, ("2021",))], chunksize=10
    )

    assert rows == 2
    assert sorted(observed["input_airport_code"].dropna().unique()) == ["DFW", "LAX"]
    assert observed["source_record_count"].sum() == 2


def test_collect_sums_one_period_per_year_without_double_counting(inputs):
    t100, _ = inputs
    write_period(t100, "2022", T100_SCHEMA, [t100_row(DFW, LAX, year=2022)])
    observed, rows = collect_observed_airports(
        [AirportSource("t100", t100, ("2021", "2022"))], chunksize=10
    )

    assert rows == 4
    assert observed.groupby("year")["source_record_count"].sum().to_dict() == {2021: 6, 2022: 2}


def test_collect_raises_when_no_row_carries_an_airport(tmp_path):
    folder = tmp_path / "t100"
    blank = t100_row(("", 0, "", ""), ("", 0, "", ""))
    blank["ORIGIN_AIRPORT_ID"] = None
    blank["DEST_AIRPORT_ID"] = None
    write_period(folder, "2021", T100_SCHEMA, [blank])

    with pytest.raises(ValueError, match="no recognizable airport columns"):
        collect_observed_airports([AirportSource("t100", folder, ("2021",))], chunksize=10)


def test_source_service_no_longer_exposes_the_old_input_readers():
    for name in ("discover_airport_inputs", "read_airport_input_chunks", "SUPPORTED_SUFFIXES"):
        assert not hasattr(source_service, name)
