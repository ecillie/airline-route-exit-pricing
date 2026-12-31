"""``airline-research visualize --only airports``: its options, files and refusals."""

import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import requests
from test_volume_storage import FakeFiles, Response

from airline_research import storage
from airline_research.cli import main
from airline_research.ingestion.common.manifest import record_period
from airline_research.util import paths
from airline_research.visualizations import airports as report
from airline_research.visualizations.run_all import run_all

AIRPORTS = ["visualize", "--only", "airports"]
T100_YEARS = tuple(str(year) for year in range(2021, 2026))
DB1B_QUARTERS = tuple(f"{year}Q{quarter}" for year in T100_YEARS for quarter in range(1, 5))[:18]
PERIODS = {"t100": T100_YEARS, "db1b": DB1B_QUARTERS, "airports": ("master",)}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(requests.Session, "request", refuse)


class AirportVolume(FakeFiles):
    """An in-memory volume that records the data files downloaded from it."""

    def __init__(self) -> None:
        super().__init__()
        self.data_downloads: list[str] = []

    def download(self, file_path: str) -> Response:
        if file_path.endswith("/data.parquet"):
            self.data_downloads.append(file_path)
        return super().download(file_path)


def airport_volume(
    tmp_path: Path,
    tables: dict[str, pa.Table] | None = None,
    *,
    missing: tuple[str, str] | None = None,
    downloaded_at: str = "2026-03-04T05:06:07+00:00",
) -> AirportVolume:
    """A volume with every period the report needs, except ``missing``.

    Each period of a source holds that source's table from ``tables``, or a one-column stand-in.
    """
    files = AirportVolume()
    for source, periods in PERIODS.items():
        table = (tables or {}).get(source, pa.table({"stand_in": [source]}))
        for period in periods:
            if (source, period) == missing:
                continue
            staged = tmp_path / "staged.parquet"
            pq.write_table(table, staged)
            folder = tmp_path / "publisher" / source
            record = record_period(
                folder,
                period,
                staged,
                rows=table.num_rows,
                url="synthetic",
                downloaded_at=downloaded_at,
            )
            storage.upload_data_file(
                files, folder / record.file, record, paths.volume_dir(source, period)
            )
    files.data_downloads.clear()  # publishing reads each upload back
    return files


def use_volume(monkeypatch, files: FakeFiles) -> None:
    client = SimpleNamespace(config=SimpleNamespace(profile=None), files=files)
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", lambda: client)


@pytest.fixture
def temporary_root(tmp_path, monkeypatch):
    """Where the command's temporary folders are made, so that what it leaves can be seen."""
    folder = tmp_path / "temporary"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


@pytest.fixture
def project_root(tmp_path, monkeypatch):
    """An empty project, also the working directory."""
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setattr(paths, "default_project_root", lambda: root)
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def volume(tmp_path, monkeypatch, temporary_root):
    """A complete volume that the command's Databricks client serves."""
    files = airport_volume(tmp_path)
    use_volume(monkeypatch, files)
    return files


@pytest.fixture
def analyses(monkeypatch, volume):
    """Stand in for the analysis; holds the options of each run."""
    seen = []
    airports = pd.DataFrame(
        {
            "airport_code": ["DFW", "LAX"],
            "latitude": [32.89, None],
            "location_status": ["matched", "matched_missing_coordinates"],
        }
    )

    def analyse(options, folder, dependencies):
        assert sorted(path.name for path in folder.iterdir()) == ["airports", "db1b", "t100"]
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


def test_no_options_writes_under_outputs_from_any_working_directory(
    project_root, analyses, monkeypatch
):
    elsewhere = project_root / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    main(AIRPORTS)

    (options,) = analyses
    assert options.chunksize == 250_000
    assert options.strict is False
    assert_reports(
        project_root / "outputs" / "airport_locations.xlsx",
        project_root / "outputs" / "airport_locations_diagnostics.json",
    )


def test_every_option_is_honored(project_root, analyses):
    workbook = project_root / "a" / "locations.xlsx"
    diagnostics_path = project_root / "b" / "diagnostics.json"

    main(
        [
            *AIRPORTS,
            "--output",
            str(workbook),
            "--diagnostics",
            str(diagnostics_path),
            "--chunksize",
            "5",
        ]
    )

    (options,) = analyses
    assert options.chunksize == 5
    assert_reports(workbook, diagnostics_path)
    assert not (project_root / "outputs").exists()


@pytest.mark.parametrize(
    "missing",
    [("airports", "master"), ("t100", "2021"), ("db1b", "2025Q2")],
    ids=["no master table", "no T-100 year", "no DB1B quarter"],
)
def test_an_incomplete_volume_stops_before_any_download(
    project_root, tmp_path, monkeypatch, temporary_root, missing
):
    files = airport_volume(tmp_path, missing=missing)
    use_volume(monkeypatch, files)
    source, period = missing

    with pytest.raises(SystemExit) as stopped:
        main(AIRPORTS)

    assert f"lacks {source} periods {period}" in stopped.value.code
    assert f"uv run airline-research ingest --only {source}" in stopped.value.code
    assert files.data_downloads == []
    assert list(temporary_root.iterdir()) == []
    assert not (project_root / "outputs").exists()


@pytest.mark.parametrize("option", ["--input", "--master-folder"])
def test_the_folder_options_are_refused(project_root, analyses, volume, capsys, option):
    with pytest.raises(SystemExit) as stopped:
        main([*AIRPORTS, option, "x"])

    assert stopped.value.code == 2
    assert f"unrecognized arguments: {option}" in capsys.readouterr().err
    assert volume.data_downloads == []
    assert not (project_root / "outputs").exists()


def test_the_help_lists_no_folder_option(capsys):
    with pytest.raises(SystemExit):
        main([*AIRPORTS, "--help"])

    help_text = capsys.readouterr().out
    assert "--chunksize" in help_text
    assert "--input" not in help_text
    assert "--master-folder" not in help_text


def test_strict_fails_after_writing_the_files(project_root, analyses):
    with pytest.raises(SystemExit) as stopped:
        main([*AIRPORTS, "--strict"])

    assert "lacks a validated location" in stopped.value.code
    assert_reports(
        project_root / "outputs" / "airport_locations.xlsx",
        project_root / "outputs" / "airport_locations_diagnostics.json",
    )


def test_a_chunk_size_below_one_is_refused(project_root, analyses, volume):
    with pytest.raises(SystemExit) as stopped:
        main([*AIRPORTS, "--chunksize", "0"])

    assert "--chunksize must be positive" in stopped.value.code
    assert analyses == []
    assert volume.data_downloads == []
    assert not (project_root / "outputs").exists()


@pytest.mark.parametrize(
    "option",
    [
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
