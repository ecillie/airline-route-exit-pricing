"""The model run and the airline-research commands score carriers from the cleaned table."""

import json
import shutil

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.cleaning.business_model import METRIC_SPECS, run_business_model
from airline_research.cli import main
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
from airline_research.models.business_model import (
    read_scoring_settings,
    run,
    run_scoring_model,
    score_business_models,
    scoring,
)
from airline_research.util import paths
from airline_research.util.parquet_tables import read_table
from airline_research.visualizations import scoring as workbook

TABLES = ("metric_scores", "carrier_year_index_scores", "carrier_spectrum_scores")
SHEETS = [
    "carrier_year_raw_metrics",
    "carrier_year_metric_scores",
    "carrier_year_index_scores",
    "carrier_spectrum_scores",
    "metric_coverage",
    "metric_definitions",
    "spectrum_summary",
]
SUMMARY_COLUMNS = [
    "carrier",
    "carrier_name",
    "years_present",
    "revenue_index",
    "connectivity_index",
    "convenience_index",
    "comfort_index",
    "aircraft_index",
    "labor_index",
    "spectrum_score",
    "index_standard_deviation",
    "score_complete",
    "spectrum_side",
]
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
    """A folder holding the raw data and the cleaned table prepared from it."""
    root = tmp_path_factory.mktemp("sample")
    write_sources(root / "data" / "raw")
    run_business_model(raw_folder=root / "data" / "raw", base_dir=root / "cleaned")
    return root


def cleaned_metrics(sample):
    return read_table("business_model", "carrier_year_raw_metrics", base_dir=sample / "cleaned")


def direct_scores(sample, **settings):
    """The score tables as the scoring function computes them from the cleaned table."""
    results = score_business_models(cleaned_metrics(sample), **settings)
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


def test_default_scores_match_the_scoring_function_and_read_back(sample, tmp_path, monkeypatch):
    written = {}
    write_table = run.write_table

    def capture(frame, topic, table, **kwargs):
        written[table] = frame
        return write_table(frame, topic, table, **kwargs)

    monkeypatch.setattr(run, "write_table", capture)

    scores = model_scores(sample, tmp_path)

    assert_same_scores(scores, direct_scores(sample))
    assert_same_scores(scores, written)
    carriers = scores["carrier_spectrum_scores"].set_index("carrier")
    assert carriers["score_complete"].to_dict() == dict.fromkeys(CARRIERS[:-1], True) | {
        "NK": False
    }
    assert carriers["spectrum_score"].nunique() == len(CARRIERS)


@pytest.mark.parametrize(
    ("settings", "arguments"),
    [
        ({"percentile_decimals": 1}, {"decimals": 1}),
        ({"strict": True}, {"strict": True}),
    ],
)
def test_changed_settings_reach_the_scoring(sample, tmp_path, settings, arguments):
    scores = model_scores(sample, tmp_path, **settings)

    assert_same_scores(scores, direct_scores(sample, **arguments))
    default = direct_scores(sample)["carrier_spectrum_scores"]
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
    assert_same_scores(scores, direct_scores(sample))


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


def assert_workbook(path, sample, expected):
    """Every sheet of the workbook holds the values of the ``expected`` score tables."""
    sheets = pd.read_excel(path, sheet_name=None)
    assert list(sheets) == SHEETS
    carriers = expected["carrier_spectrum_scores"]
    for name, frame in {
        "carrier_year_raw_metrics": cleaned_metrics(sample),
        "carrier_year_metric_scores": expected["metric_scores"],
        "carrier_year_index_scores": expected["carrier_year_index_scores"],
        "carrier_spectrum_scores": carriers,
        "spectrum_summary": carriers[SUMMARY_COLUMNS],
    }.items():
        # A worksheet holds no name for the column axis, which the saved tables can carry.
        written = frame.reset_index(drop=True).rename_axis(columns=None)
        pd.testing.assert_frame_equal(
            sheets[name], written, check_dtype=False, rtol=1e-12, obj=name
        )

    definitions = sheets["metric_definitions"]
    assert definitions["metric"].tolist() == [metric.name for metric in METRIC_SPECS]
    assert definitions["direction"].tolist() == [
        "higher_to_fsnc" if metric.higher_is_fsnc else "higher_to_lcc" for metric in METRIC_SPECS
    ]
    coverage = sheets["metric_coverage"].set_index("metric")
    present = cleaned_metrics(sample)[list(coverage.index)].notna().sum()
    assert coverage["carrier_years_present"].to_dict() == present.to_dict()
    assert coverage["carrier_years_total"].tolist() == [10] * len(METRIC_SPECS)
    assert coverage["coverage_ratio"].tolist() == pytest.approx((present / 10).tolist())
    # NK files no P-6, so some measure is missing for its two years.
    assert coverage["coverage_ratio"].min() == pytest.approx(0.8)


def test_the_workbook_is_rebuilt_from_the_saved_tables(sample, tmp_path, monkeypatch):
    saved = model_scores(sample, tmp_path / "models", percentile_decimals=1)

    def fail(*args, **kwargs):
        raise AssertionError("the scoring model ran")

    monkeypatch.setattr(scoring, "_carrier_scores", fail)
    monkeypatch.setattr(workbook, "cleaned_dir", lambda: sample / "cleaned")
    monkeypatch.setattr(workbook, "models_dir", lambda: tmp_path / "models")
    path = tmp_path / "new" / "scores.xlsx"

    workbook.write_scoring_workbook(path)

    assert_workbook(path, sample, saved)


MODEL = ["model", "--only", "business_model"]
VISUALIZE = ["visualize", "--only", "scoring"]
REPORTS = ["business_model_spectrum.xlsx", "diagnostics.json"]


@pytest.fixture
def project(sample, tmp_path, monkeypatch):
    """A project holding the sample's cleaned table, with the command run inside it."""
    shutil.copytree(sample / "cleaned", tmp_path / "data" / "cleaned")
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def saved_scores(project):
    models = project / "data" / "models"
    return {name: read_table("business_model", name, base_dir=models) for name in TABLES}


@pytest.mark.parametrize(
    ("options", "settings"),
    [
        ([], {}),
        (["--percentile-decimals", "1"], {"decimals": 1}),
        (["--strict"], {"strict": True}),
    ],
)
def test_model_command_writes_the_score_tables_and_no_report(sample, project, options, settings):
    main([*MODEL, *options])

    assert_same_scores(saved_scores(project), direct_scores(sample, **settings))
    assert not (project / "outputs").exists()


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize(
    ("options", "folder"),
    [
        ([], "outputs/business_model_spectrum"),
        (["--output-dir", "elsewhere"], "elsewhere"),
    ],
)
def test_visualize_command_writes_the_workbook_and_diagnostics(
    sample, project, strict, options, folder
):
    main([*MODEL, *(["--strict"] if strict else [])])

    main([*VISUALIZE, *options])

    output = project / folder
    assert sorted(path.name for path in output.iterdir()) == REPORTS
    assert_workbook(
        output / "business_model_spectrum.xlsx", sample, direct_scores(sample, strict=strict)
    )
    diagnostics = json.loads((output / "diagnostics.json").read_text())
    assert set(diagnostics) == {
        "method",
        "normalization",
        "spectrum",
        "scope",
        "strict",
        "carrier_years",
        "carriers",
        "complete_carrier_scores",
    }
    assert diagnostics["strict"] is strict
    assert (diagnostics["carrier_years"], diagnostics["carriers"]) == (10, 5)
    assert diagnostics["complete_carrier_scores"] == 4


def test_a_plain_visualize_writes_both_scoring_reports(project):
    main([*MODEL, "--strict"])

    # Only the scoring tables are saved, so the route-exit report fails after scoring is written.
    with pytest.raises(SystemExit):
        main(["visualize"])

    output = project / "outputs" / "business_model_spectrum"
    assert sorted(path.name for path in output.iterdir()) == REPORTS
    assert json.loads((output / "diagnostics.json").read_text())["strict"] is True


def test_scores_saved_without_settings_are_not_reported(project):
    main(MODEL)
    (project / "data/models/business_model/carrier_spectrum_scores.settings.json").unlink()

    with pytest.raises(SystemExit) as stopped:
        main(VISUALIZE)

    assert "uv run airline-research model --only business_model" in stopped.value.code
    assert not (project / "outputs").exists()


def test_a_failed_table_write_leaves_no_settings_of_an_earlier_run(sample, tmp_path, monkeypatch):
    model_scores(sample, tmp_path, strict=True)

    def fail(*args, **kwargs):
        raise ValueError("write stopped")

    monkeypatch.setattr(run, "write_table", fail)

    with pytest.raises(ValueError, match="write stopped"):
        model_scores(sample, tmp_path)

    with pytest.raises(FileNotFoundError):
        read_scoring_settings(tmp_path / "business_model" / "carrier_spectrum_scores.parquet")


def test_missing_cleaned_table_stops_the_model_command(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)

    with pytest.raises(SystemExit) as stopped:
        main(MODEL)

    assert (
        "uv run python -m airline_research.cleaning.run_all --only business_model"
        in stopped.value.code
    )
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "option",
    [
        "--t100",
        "--db1b",
        "--on-time",
        "--p12",
        "--p6",
        "--p10",
        "--b43",
        "--cbd-folder",
        "--metrics-csv",
        "--start-year",
        "--end-year",
        "--carriers",
        "--min-departures",
        "--min-db1b-quarters",
        "--min-ontime-months",
        "--on-time-carrier-basis",
    ],
)
def test_raw_data_and_cleaning_options_are_refused(option, capsys):
    with pytest.raises(SystemExit):
        main([*MODEL, option, "x"])

    assert f"unrecognized arguments: {option}" in capsys.readouterr().err
