"""Where and in what format the airport command writes its results."""

import json

import pandas as pd
import pytest

from airline_research.airports import cli
from airline_research.util import paths


@pytest.fixture
def project_root(tmp_path, monkeypatch):
    root = tmp_path / "project"
    airports = pd.DataFrame(
        {
            "airport_code": ["DFW", "LAX"],
            "latitude": [32.89, None],
            "location_status": ["matched", "matched_missing_coordinates"],
        }
    )
    monkeypatch.setattr(paths, "default_project_root", lambda: root)
    monkeypatch.setattr(cli, "run_airport_location_analysis", lambda *_: (airports, 2, 7, "reused"))
    monkeypatch.chdir(tmp_path)
    return root


def assert_locations_workbook(path):
    written = pd.read_excel(path)
    assert list(written.columns) == ["airport_code", "latitude", "location_status"]
    assert list(written["airport_code"]) == ["DFW", "LAX"]
    assert written["latitude"].iloc[0] == 32.89
    assert pd.isna(written["latitude"].iloc[1])


def test_no_flags_writes_workbook_and_diagnostics_under_outputs(project_root, tmp_path):
    assert cli.main([]) == 0

    workbook = project_root / "outputs" / "airport_locations.xlsx"
    assert_locations_workbook(workbook)
    diagnostics_path = project_root / "outputs" / "airport_locations_diagnostics.json"
    diagnostics = json.loads(diagnostics_path.read_text(encoding="utf-8"))
    assert diagnostics["output"] == str(workbook.resolve())
    assert diagnostics["airport_rows"] == 2
    assert not (tmp_path / "output").exists()


def test_output_flags_pointing_elsewhere_are_honored(project_root, tmp_path):
    workbook = tmp_path / "elsewhere" / "locations.xlsx"
    diagnostics_path = tmp_path / "other" / "diagnostics.json"

    status = cli.main(["--output", str(workbook), "--diagnostics", str(diagnostics_path)])

    assert status == 0
    assert_locations_workbook(workbook)
    diagnostics = json.loads(diagnostics_path.read_text(encoding="utf-8"))
    assert diagnostics["output"] == str(workbook.resolve())
    assert not (project_root / "outputs").exists()
