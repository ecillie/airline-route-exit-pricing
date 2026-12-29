"""The report run_all redraws every report from saved tables and carries on past a failure."""

import json
import shutil

import pandas as pd
import pytest

from airline_research.cleaning.business_model import METRIC_SPECS
from airline_research.cli import main
from airline_research.models.business_model import run_scoring_model, scoring
from airline_research.models.route_exits import run_exit_model
from airline_research.util import log, paths
from airline_research.util.parquet_tables import write_table
from airline_research.visualizations.run_all import ReportError, run_all

ROUTE_EXIT_FILES = ("airline_route_exits.txt", "route_exit_summary_tables.xlsx")
WORKBOOK = "business_model_spectrum/business_model_spectrum.xlsx"
DIAGNOSTICS = "business_model_spectrum/diagnostics.json"
SCORING_FILES = (WORKBOOK, DIAGNOSTICS)
FIGURES = (
    "ulcc/robustness_checks/event_study_log_average_fare.png",
    "ulcc/robustness_checks/spillover_event_study_log1p_spillover_seats.png",
    "ulcc/robustness_checks/specification_stability/specification_stability_log_average_fare.png",
)


def save_route_exit_tables(root):
    """AA leaves AUS-BOS after a year while DL stays on it."""
    months = pd.period_range("2018-01", "2020-12", freq="M")
    monthly = pd.DataFrame(
        [
            {
                "route": "AUS-BOS",
                "airport_1": "AUS",
                "airport_2": "BOS",
                "city_1": "Austin, TX",
                "city_2": "Boston, MA",
                "carrier": carrier,
                "carrier_name": f"{carrier} Airlines",
                "month": month,
                "active": True,
                "departures": 2.0,
                "seats": 200.0,
                "passengers": 160.0,
            }
            for carrier, flown in (("AA", months[:12]), ("DL", months))
            for month in flown
        ]
    )
    detail = pd.DataFrame(
        {
            "route": "AUS-BOS",
            "carrier": "AA",
            "month": months[:12],
            "operator": "MQ",
            "performed_flights": 2,
        }
    )
    for name, frame in (
        ("marketing_monthly_routes", monthly),
        ("operator_monthly_routes", monthly),
        ("marketing_operator_detail", detail),
    ):
        write_table(frame, "route_exits", name, base_dir=root / "data" / "cleaned")
    run_exit_model(cleaned_base_dir=root / "data" / "cleaned", base_dir=root / "data" / "models")


def save_scoring_tables(root):
    raw = pd.DataFrame(
        [
            {"carrier": carrier, "carrier_name": f"{carrier} Airlines", "year": 2019}
            | {metric.name: float(rank) for metric in METRIC_SPECS}
            for rank, carrier in enumerate(("AA", "NK", "WN"))
        ]
    )
    cleaned = root / "data" / "cleaned"
    write_table(raw, "business_model", "carrier_year_raw_metrics", base_dir=cleaned)
    run_scoring_model(cleaned_base_dir=cleaned, base_dir=root / "data" / "models")


def save_figure_tables(root):
    estimates = {"coefficient": [1.0, 2.0], "ci_lower": [0.0, 1.0], "ci_upper": [2.0, 3.0]}
    ulcc = root / "data" / "models" / "ulcc"
    for table, outcome in (
        ("event_study_coefficients", "log_average_fare"),
        ("spillover_event_study_coefficients", "log1p_spillover_seats"),
    ):
        frame = pd.DataFrame({"outcome": outcome, "event_time": [-2, 0], **estimates})
        write_table(frame, "robustness_checks", table, base_dir=ulcc)
    stability = pd.DataFrame(
        {"specification_number": [1, 2], "specification": ["a_b", "c_d"], **estimates}
    )
    write_table(
        stability,
        "specification_stability",
        "specification_stability_log_average_fare",
        base_dir=ulcc / "robustness_checks",
    )


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project with every saved table, in which running a model again fails."""
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)
    save_route_exit_tables(tmp_path)
    save_scoring_tables(tmp_path)
    save_figure_tables(tmp_path)
    # The route-exit model's inputs are gone, and the scoring step raises.
    shutil.rmtree(tmp_path / "data" / "cleaned" / "route_exits")

    def fail(*args, **kwargs):
        raise AssertionError("the scoring model ran")

    monkeypatch.setattr(scoring, "_carrier_scores", fail)
    return tmp_path


def save_thesis_tables(root):
    rows = pd.DataFrame(
        {"year": 2022, "quarter": 3, "treatment": [0, 1], "log_average_fare": [5.0, 5.5]}
    )
    passengers = pd.DataFrame(
        {"year": 2022, "quarter": 3, "group": ["ALB", "SYR", "National"], "passengers": 100}
    )
    event_study = pd.DataFrame(
        {"event_time": [-1.0], "coefficient": [0.1], "ci_lower": [0.0], "ci_upper": [0.2]}
    )
    cleaned = root / "data" / "cleaned"
    write_table(rows, "thesis_construction", "route_carrier_quarters", base_dir=cleaned)
    write_table(passengers, "thesis_construction", "passengers_by_quarter", base_dir=cleaned)
    write_table(
        event_study, "thesis_construction", "event_study", base_dir=root / "data" / "models"
    )


def records(path):
    """The records of the log file at ``path``."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def counts(path):
    """Each record's service, topic, message and file count."""
    return [
        (entry["service"], entry["service_type"], entry["msg"], entry.get("files"))
        for entry in records(path)
    ]


def written_under(folder):
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}


def test_the_command_writes_every_report_from_the_saved_tables(project, capsys):
    path = log.configure()

    main(["visualize"])

    assert written_under(project / "outputs") == {*ROUTE_EXIT_FILES, *SCORING_FILES, *FIGURES}
    assert capsys.readouterr().out == ""
    written = [entry for entry in counts(path) if entry[3] is not None]
    assert written == [
        ("visualization", "route_exits", "2 files written", 2),
        ("visualization", "scoring", "2 files written", 2),
        ("visualization", "robustness_figures", "3 files written", 3),
    ]


def test_the_thesis_figures_are_drawn_only_when_named(project):
    save_thesis_tables(project)

    main(["visualize"])
    assert not (project / "outputs" / "thesis_construction").exists()

    main(["visualize", "--only", "thesis_construction"])
    assert written_under(project / "outputs" / "thesis_construction") == {
        "parallel_trends.png",
        "passengers_by_quarter.png",
        "event_study.png",
    }


@pytest.mark.parametrize(
    ("missing", "report", "others"),
    [
        ("route_exits", "route_exits", {*SCORING_FILES, *FIGURES}),
        ("business_model", "scoring", {*ROUTE_EXIT_FILES, *FIGURES}),
    ],
)
def test_a_report_that_cannot_be_built_is_named_after_the_others_are_written(
    project, missing, report, others
):
    shutil.rmtree(project / "data" / "models" / missing)

    with pytest.raises(SystemExit) as stopped:
        main(["visualize"])

    # A string code is printed alone and exits with status 1.
    assert stopped.value.code.startswith(
        f"ReportError: Reports failed for {report} (FileNotFoundError: "
    )
    assert written_under(project / "outputs") == others


def test_an_unreadable_figure_table_fails_only_the_figures(project):
    path = log.configure()
    table = project / "data" / "models" / "ulcc" / "robustness_checks"
    (table / "event_study_coefficients.parquet").write_bytes(b"not parquet")

    with pytest.raises(ReportError) as raised:
        run_all()

    assert list(raised.value.failures) == ["robustness_figures"]
    assert list(raised.value.written) == ["route_exits", "scoring"]
    [failure] = [entry for entry in records(path) if "traceback" in entry]
    assert (failure["level"], failure["service"], failure["service_type"]) == (
        "DEBUG",
        "visualization",
        "robustness_figures",
    )


def test_missing_figure_tables_are_listed_and_the_command_succeeds(project):
    shutil.rmtree(project / "data" / "models" / "ulcc")
    path = log.configure()

    main(["visualize"])

    logged = counts(path)
    for table in (
        "event_study_coefficients",
        "spillover_event_study_coefficients",
        "specification_stability/specification_stability_*",
    ):
        skipped = f"skipped {table}: not saved"
        assert ("visualization", "robustness_figures", skipped, None) in logged
    assert ("visualization", "robustness_figures", "0 files written", 0) in logged
    assert written_under(project / "outputs") == {*ROUTE_EXIT_FILES, *SCORING_FILES}


def test_only_builds_the_named_report_under_the_given_folders(project, tmp_path):
    result = run_all(
        "scoring",
        cleaned_base_dir=project / "data" / "cleaned",
        models_base_dir=project / "data" / "models",
        output_dir=tmp_path / "elsewhere",
    )

    assert result == {"scoring": tuple(tmp_path / "elsewhere" / name for name in SCORING_FILES)}
    assert written_under(tmp_path / "elsewhere") == set(SCORING_FILES)
    assert not (project / "outputs").exists()


def test_an_unknown_report_is_refused_before_anything_is_written(project):
    with pytest.raises(ValueError, match="robustness_figures"):
        run_all("ulcc")

    assert not (project / "outputs").exists()
