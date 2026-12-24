"""``airline-research visualize --only airports``: its options, files and refusals."""

import json

import pandas as pd
import pytest
import requests

from airline_research.cli import main
from airline_research.ingestion.common.manifest import record_period
from airline_research.util import paths
from airline_research.visualizations import airports as report
from airline_research.visualizations.run_all import run_all

AIRPORTS = ["visualize", "--only", "airports"]
INGEST_COMMAND = "uv run airline-research ingest --only airports"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(requests.Session, "request", refuse)


def record_master(folder):
    staged = folder.parent / "staged.parquet"
    staged.parent.mkdir(parents=True, exist_ok=True)
    staged.write_bytes(b"the analysis is stubbed, so this is never read")
    record_period(
        folder, "master", staged, rows=1, url="synthetic", downloaded_at="2026-03-04T05:06:07+00:00"
    )


@pytest.fixture
def project_root(tmp_path, monkeypatch):
    """A project, also the working directory, with a recorded master table."""
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)
    monkeypatch.chdir(tmp_path)
    record_master(tmp_path / "data" / "raw" / "airports")
    return tmp_path


@pytest.fixture
def analyses(monkeypatch):
    """Stand in for the analysis; holds the options of each run."""
    seen = []
    airports = pd.DataFrame(
        {
            "airport_code": ["DFW", "LAX"],
            "latitude": [32.89, None],
            "location_status": ["matched", "matched_missing_coordinates"],
        }
    )

    def analyse(options, dependencies):
        seen.append(options)
        return airports, 2, 7

    monkeypatch.setattr(report, "run_airport_location_analysis", analyse)
    return seen


def assert_reports(workbook, diagnostics_path):
    written = pd.read_excel(workbook)
    assert list(written["airport_code"]) == ["DFW", "LAX"]
    assert written["latitude"].iloc[0] == 32.89
    assert pd.isna(written["latitude"].iloc[1])
    diagnostics = json.loads(diagnostics_path.read_text(encoding="utf-8"))
    assert diagnostics["output"] == str(workbook.resolve())
    assert diagnostics["airport_rows"] == 2


def test_no_options_reads_the_raw_folders_from_any_working_directory(
    project_root, analyses, monkeypatch
):
    elsewhere = project_root / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    main(AIRPORTS)

    (options,) = analyses
    raw = paths.raw_dir()
    assert options.inputs == (raw / "t100", raw / "db1b")
    assert options.master_folder == raw / "airports"
    assert options.chunksize == 250_000
    assert options.strict is False
    assert_reports(
        project_root / "outputs" / "airport_locations.xlsx",
        project_root / "outputs" / "airport_locations_diagnostics.json",
    )


def test_every_option_is_honored(project_root, analyses):
    master = project_root / "elsewhere" / "airports"
    record_master(master)
    workbook = project_root / "a" / "locations.xlsx"
    diagnostics_path = project_root / "b" / "diagnostics.json"

    main(
        [
            *AIRPORTS,
            "--input",
            "x/t100",
            "--master-folder",
            str(master),
            "--output",
            str(workbook),
            "--diagnostics",
            str(diagnostics_path),
            "--chunksize",
            "5",
        ]
    )

    (options,) = analyses
    assert [str(folder) for folder in options.inputs] == ["x/t100"]
    assert options.master_folder == master
    assert options.chunksize == 5
    assert_reports(workbook, diagnostics_path)
    assert not (project_root / "outputs").exists()


@pytest.mark.parametrize("state", ["never downloaded", "file deleted"])
def test_a_missing_master_table_names_the_ingest_command(project_root, analyses, state):
    folder = project_root / "data" / "raw" / "airports"
    if state == "never downloaded":
        folder = project_root / "empty"
    else:
        (folder / "master.parquet").unlink()

    with pytest.raises(SystemExit) as stopped:
        main([*AIRPORTS, "--master-folder", str(folder)])

    assert INGEST_COMMAND in stopped.value.code
    assert "\n" not in stopped.value.code
    assert analyses == []
    assert not (project_root / "outputs").exists()


def test_strict_fails_after_writing_the_files(project_root, analyses):
    with pytest.raises(SystemExit) as stopped:
        main([*AIRPORTS, "--strict"])

    assert "lacks a validated location" in stopped.value.code
    assert_reports(
        project_root / "outputs" / "airport_locations.xlsx",
        project_root / "outputs" / "airport_locations_diagnostics.json",
    )


def test_a_chunk_size_below_one_is_refused(project_root, analyses):
    with pytest.raises(SystemExit) as stopped:
        main([*AIRPORTS, "--chunksize", "0"])

    assert "--chunksize must be positive" in stopped.value.code
    assert analyses == []


@pytest.mark.parametrize(
    "option",
    [
        ["--input", "x/t100"],
        ["--master-folder", "x"],
        ["--output", "x.xlsx"],
        ["--diagnostics", "x.json"],
        ["--chunksize", "5"],
        ["--strict"],
    ],
    ids=lambda option: option[0],
)
def test_an_airport_option_needs_only_airports(project_root, analyses, capsys, option):
    with pytest.raises(SystemExit) as stopped:
        main(["visualize", *option])

    assert stopped.value.code == 2
    assert f"{option[0]} needs --only airports" in capsys.readouterr().err
    assert analyses == []


def test_refresh_master_is_no_longer_an_option(project_root, analyses, capsys):
    with pytest.raises(SystemExit):
        main([*AIRPORTS, "--refresh-master"])

    assert "unrecognized arguments: --refresh-master" in capsys.readouterr().err
    assert analyses == []


def test_the_named_report_is_written_under_the_output_folder(project_root, analyses):
    folder = project_root / "chosen"

    result = run_all("airports", output_dir=folder)

    workbook = folder / "airport_locations.xlsx"
    diagnostics_path = folder / "airport_locations_diagnostics.json"
    assert result == {"airports": (workbook, diagnostics_path)}
    assert_reports(workbook, diagnostics_path)
