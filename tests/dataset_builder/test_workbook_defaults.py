"""The dataset builder's workbooks default to outputs/ and still honor the output flags."""

import pandas as pd
import pytest

from airline_research.dataset_builder import final_pipeline, flights_pipeline
from airline_research.dataset_builder.commands import domain
from airline_research.util import paths

FLIGHTS = pd.DataFrame({"route": ["AUS-BOS"], "carrier": ["AA"]})


@pytest.fixture
def root(tmp_path, monkeypatch):
    for module in (paths, domain, final_pipeline):
        monkeypatch.setattr(module, "default_project_root", lambda: tmp_path)
    monkeypatch.setattr(flights_pipeline, "flight_pipeline", lambda raw_data_dir: FLIGHTS)
    monkeypatch.setattr(final_pipeline, "flight_pipeline", lambda raw_data_dir: FLIGHTS)
    monkeypatch.setattr(final_pipeline, "match_flights_exit", lambda flights: flights)
    monkeypatch.setattr(final_pipeline, "add_carrier_type", lambda flights, score_path: flights)
    monkeypatch.setattr(final_pipeline, "write_diagnostics", lambda flights, diagnostics_dir: {})
    return tmp_path


def test_final_command_writes_the_initial_workbook_to_outputs(root):
    final_pipeline.main([])

    assert (root / "outputs" / "initial_flights.xlsx").is_file()


def test_final_pipeline_call_writes_the_initial_workbook_to_outputs(root):
    final_pipeline.final_pipeline()

    assert (root / "outputs" / "initial_flights.xlsx").is_file()


@pytest.mark.parametrize("command", [flights_pipeline, final_pipeline])
def test_output_flag_overrides_the_default(root, command):
    chosen = root / "elsewhere" / "chosen.xlsx"
    command.main(["--output-path", str(chosen)])

    assert chosen.is_file()
