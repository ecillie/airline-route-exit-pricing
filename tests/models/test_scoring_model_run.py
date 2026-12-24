"""Cleaning then the model run scores carriers as the business_model command scores raw data."""

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.business_model import cli
from airline_research.business_model.domain import business_model_options_from_namespace
from airline_research.business_model.use_cases import (
    BusinessModelDependencies,
    run_business_model_analysis,
)
from airline_research.cleaning.business_model import run_business_model
from airline_research.ingestion.b43 import B43_SCHEMA
from airline_research.ingestion.common.manifest import record_period
from airline_research.ingestion.custom import ingest_custom
from airline_research.ingestion.custom.schema import CBD_SCHEMA
from airline_research.ingestion.db1b import DB1B_SCHEMA
from airline_research.ingestion.on_time import ON_TIME_SCHEMA
from airline_research.ingestion.p6 import P6_SCHEMA
from airline_research.ingestion.p10 import P10_SCHEMA
from airline_research.ingestion.p12 import P12_SCHEMA
from airline_research.ingestion.t100 import T100_SCHEMA
from airline_research.models.business_model import run, run_scoring_model, scoring
from airline_research.util.parquet_tables import read_table

TABLES = ("metric_scores", "carrier_year_index_scores", "carrier_spectrum_scores")
YEARS = (2019, 2024)
AIRPORTS = ("ATL", "BOS", "CLT", "DEN", "EWR")
# Every measure differs between carriers. NK files no P-6, so its labor index stays partial.
CARRIERS = ("AA", "DL", "UA", "WN", "NK")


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


def segments(year):
    rows = []
    for rank, carrier in enumerate(CARRIERS):
        growth = 1 if year == YEARS[0] else 1 + rank / 7
        # Carriers past the first also fly to extra destinations.
        legs = [(airport, "ORD") for airport in AIRPORTS]
        legs += [("ATL", f"X{extra}") for extra in range(rank)]
        for origin, destination in legs:
            departures = 300.0 + 40 * rank
            seats = departures * (100 + 13 * rank) * growth
            rows.append(
                {
                    "YEAR": year,
                    "CLASS": "F",
                    "UNIQUE_CARRIER": carrier,
                    "UNIQUE_CARRIER_NAME": f"{carrier} Airlines",
                    "ORIGIN": origin,
                    "DEST": destination,
                    "DEPARTURES_PERFORMED": departures,
                    "SEATS": seats,
                    "PASSENGERS": seats * (0.9 - 0.04 * rank),
                    "DISTANCE": 600.0 + 85 * rank,
                    "AIR_TIME": departures * (90 + 11 * rank),
                }
            )
    return rows


def fare(year, quarter, rank, carrier):
    return {
        "Year": year,
        "Quarter": quarter,
        "OriginCountry": "US",
        "DestCountry": "US",
        "TkCarrier": carrier,
        "RPCarrier": carrier,
        "OpCarrier": carrier,
        "MktFare": 300.0 - 37 * rank + quarter + (year - YEARS[0]),
        "Passengers": 1.0,
    }


def flights(year, month):
    return [
        {
            "YEAR": year,
            "MONTH": month,
            "MKT_UNIQUE_CARRIER": carrier,
            "OP_UNIQUE_CARRIER": carrier,
            "DEP_DEL15": float(flight < rank),
            "ARR_DEL15": float(flight <= rank),
            "CANCELLED": 0.0,
            "DIVERTED": 0.0,
        }
        for rank, carrier in enumerate(CARRIERS)
        for flight in range(7)
    ]


def filing(year, quarter, carrier, **values):
    return {
        "YEAR": year,
        "QUARTER": quarter,
        "UNIQUE_CARRIER": carrier,
        "UNIQUE_CARRIER_NAME": f"{carrier} Airlines",
        "REGION": "D",
        **values,
    }


def write_sources(raw):
    write_periods(raw / "t100", T100_SCHEMA, {str(year): segments(year) for year in YEARS})
    write_periods(
        raw / "db1b",
        DB1B_SCHEMA,
        {
            f"{year}Q{quarter}": [fare(year, quarter, *item) for item in enumerate(CARRIERS)]
            for year in YEARS
            for quarter in range(1, 5)
        },
    )
    write_periods(
        raw / "on_time",
        ON_TIME_SCHEMA,
        {f"{year}-{month:02}": flights(year, month) for year in YEARS for month in range(1, 13)},
    )
    for name, schema, filers, money in (
        (
            "p12",
            P12_SCHEMA,
            CARRIERS,
            {
                "OP_EXPENSES": 900.0,
                "TRANS_REV_PAX": 700.0,
                "OP_REVENUES": 1000.0,
                "PROP_BAG": 20.0,
                "RES_CANCEL_FEES": 9.0,
            },
        ),
        ("p6", P6_SCHEMA, CARRIERS[:-1], {"SALARIES_BENEFITS": 100.0}),
    ):
        write_periods(
            raw / name,
            schema,
            {
                str(year): [
                    filing(
                        year,
                        quarter,
                        carrier,
                        **{key: value * (1 + rank**2 / 9) for key, value in money.items()},
                    )
                    for quarter in range(1, 5)
                    for rank, carrier in enumerate(filers)
                ]
                for year in YEARS
            },
        )
    write_periods(
        raw / "p10",
        P10_SCHEMA,
        {
            str(year): [
                {
                    "YEAR": year,
                    "UNIQUE_CARRIER": carrier,
                    "UNIQUE_CARRIER_NAME": f"{carrier} Airlines",
                    "ENTITY": "D",
                    "TOTAL": 500 + 90 * rank,
                    "PILOTS_COPILOTS": 30 + 11 * rank,
                    "OTHER_FLT_PERS": 80 + 3 * rank,
                }
                for rank, carrier in enumerate(CARRIERS)
            ]
            for year in YEARS
        },
    )
    write_periods(
        raw / "b43",
        B43_SCHEMA,
        {
            str(year): [
                {
                    "YEAR": year,
                    "UNIQUE_CARRIER": carrier,
                    "TAIL_NUMBER": f"{carrier}{tail}",
                    "MODEL": "A320-200" if tail < rank else "B737-800",
                }
                for rank, carrier in enumerate(CARRIERS)
                for tail in range(2 * rank + 2)
            ]
            for year in YEARS
        },
    )
    custom = raw / "custom"
    custom.mkdir()
    lines = [",".join(CBD_SCHEMA.names)]
    lines += [
        f"{carrier},,{year},{airport},1.0,10.0,{7 + 3 * rank},,,,"
        for year in YEARS
        for rank, carrier in enumerate(CARRIERS)
        for airport in AIRPORTS
    ]
    csv = custom / "airport_cbd_distances.csv"
    csv.write_text("\n".join(lines) + "\n")
    ingest_custom(csv, custom)


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    """A folder holding the raw data the command reads by default, and its cleaned table."""
    root = tmp_path_factory.mktemp("sample")
    write_sources(root / "data" / "raw")
    run_business_model(raw_folder=root / "data" / "raw", base_dir=root / "cleaned")
    return root


def command_scores(sample, monkeypatch, *argv):
    """The score tables as the business_model command computes them from the raw data."""
    monkeypatch.chdir(sample)
    options = business_model_options_from_namespace(cli.build_parser().parse_args(list(argv)))
    dependencies = BusinessModelDependencies(
        read_prepared=pd.read_csv,
        default_ontime=cli._default_ontime_inputs,
        build_raw=cli.build_raw_metrics,
        publish_cbd_template=lambda top_airports, output_dir: None,
        score=cli.score_business_models,
    )
    results = run_business_model_analysis(options, dependencies)[3]
    return dict(
        zip(
            TABLES,
            (results.metric_scores, results.carrier_year_indices, results.carrier_scores),
            strict=True,
        )
    )


def model_scores(sample, out, **settings):
    paths = run_scoring_model(cleaned_base_dir=sample / "cleaned", base_dir=out, **settings)

    assert paths == {name: out / "business_model" / f"{name}.parquet" for name in TABLES}
    return {name: read_table("business_model", name, base_dir=out) for name in TABLES}


def assert_same_scores(actual, expected):
    for name in TABLES:
        pd.testing.assert_frame_equal(
            actual[name], expected[name], check_exact=True, check_index_type=True
        )
        # assert_frame_equal treats 1 and 1.0, or None, NaN and pd.NA, as equal in object columns.
        pd.testing.assert_frame_equal(actual[name].map(type), expected[name].map(type))


def test_default_scores_match_the_command_and_read_back(sample, tmp_path, monkeypatch):
    written = {}
    write_table = run.write_table

    def capture(frame, topic, table, **kwargs):
        written[table] = frame
        return write_table(frame, topic, table, **kwargs)

    monkeypatch.setattr(run, "write_table", capture)

    scores = model_scores(sample, tmp_path)

    assert_same_scores(scores, command_scores(sample, monkeypatch))
    assert_same_scores(scores, written)
    carriers = scores["carrier_spectrum_scores"].set_index("carrier")
    assert carriers["score_complete"].to_dict() == dict.fromkeys(CARRIERS[:-1], True) | {
        "NK": False
    }
    assert carriers["spectrum_score"].nunique() == len(CARRIERS)


@pytest.mark.parametrize(
    ("settings", "argv"),
    [
        ({"percentile_decimals": 1}, ["--percentile-decimals", "1"]),
        ({"strict": True}, ["--strict"]),
    ],
)
def test_changed_settings_match_the_command(sample, tmp_path, monkeypatch, settings, argv):
    scores = model_scores(sample, tmp_path, **settings)

    assert_same_scores(scores, command_scores(sample, monkeypatch, *argv))
    default = command_scores(sample, monkeypatch)["carrier_spectrum_scores"]
    assert not scores["carrier_spectrum_scores"]["spectrum_score"].equals(default["spectrum_score"])


def test_no_decimals_leaves_the_ranks_unrounded(sample, tmp_path):
    ranks = model_scores(sample, tmp_path, percentile_decimals=None)["metric_scores"]

    # Ten carrier-years rank in ninths, which three decimals would cut short.
    assert 1 / 9 in ranks["percent_rank"].to_numpy()


def test_defaults_are_the_data_folders(sample, tmp_path, monkeypatch):
    monkeypatch.setattr(run, "cleaned_dir", lambda: sample / "cleaned")
    monkeypatch.setattr(run, "models_dir", lambda: tmp_path)

    run_scoring_model()

    scores = {name: read_table("business_model", name, base_dir=tmp_path) for name in TABLES}
    assert_same_scores(scores, command_scores(sample, monkeypatch))


def test_missing_cleaned_table_names_the_file_and_command(tmp_path):
    with pytest.raises(FileNotFoundError) as error:
        run_scoring_model(cleaned_base_dir=tmp_path / "cleaned", base_dir=tmp_path / "out")

    missing = tmp_path / "cleaned" / "business_model" / "carrier_year_raw_metrics.parquet"
    assert str(missing) in str(error.value)
    assert "python -m airline_research.cleaning.run_all --only business_model" in str(error.value)
    assert not (tmp_path / "out").exists()


def test_a_failure_part_way_through_scoring_keeps_earlier_files(sample, tmp_path, monkeypatch):
    model_scores(sample, tmp_path)
    before = {path.name: path.read_bytes() for path in (tmp_path / "business_model").iterdir()}

    def fail(metric_scores):
        raise RuntimeError("scoring stopped")

    # The metric and carrier-year tables are already computed when this step runs.
    monkeypatch.setattr(scoring, "_carrier_scores", fail)

    with pytest.raises(RuntimeError, match="scoring stopped"):
        model_scores(sample, tmp_path, percentile_decimals=1)

    after = {path.name: path.read_bytes() for path in (tmp_path / "business_model").iterdir()}
    assert after == before
