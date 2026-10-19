"""Compare dataset command effects with retained Phase 0 default captures."""

import json
from collections.abc import Callable, Sequence
from pathlib import Path

import pandas as pd
import pytest

from airline_research.dataset_builder import final_pipeline as final_command
from airline_research.dataset_builder import flights_pipeline as flight_command
from airline_research.dataset_builder import identify_exits as exit_command
from airline_research.dataset_builder.commands import domain


def working_directory() -> Path:
    return Path.cwd()


def normalized_path(path: str | Path) -> str:
    return str(path).replace(str(Path.cwd()), "<tmp>")


def record_excel_output(
    frame: pd.DataFrame, path: str | Path, *, index: bool = False
) -> None:
    print(f"write:{normalized_path(path)}:{index}")


def build_example_flights(raw_data_dir: str | Path) -> pd.DataFrame:
    print(f"build:{normalized_path(raw_data_dir)}")
    return pd.DataFrame({"carrier": ["F9"]})


def build_example_final_panel(
    output_path: str | Path, diagnostics_dir: str | Path
) -> pd.DataFrame:
    print(f"final:{normalized_path(output_path)}:{normalized_path(diagnostics_dir)}")
    return pd.DataFrame({"carrier": ["F9"]})


def read_example_flights(path: Path) -> pd.DataFrame:
    print(f"read:{normalized_path(path)}")
    return pd.DataFrame({"carrier": ["F9"]})


def match_example_exits(flights: pd.DataFrame) -> pd.DataFrame:
    print(f"match:{len(flights)}")
    return flights


@pytest.fixture
def default_command_dependencies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(domain, "default_project_root", working_directory)
    monkeypatch.setattr(final_command, "default_project_root", working_directory)
    monkeypatch.setattr(exit_command, "default_project_root", working_directory)
    monkeypatch.setattr(final_command, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(exit_command, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(pd.DataFrame, "to_excel", record_excel_output)
    monkeypatch.setattr(flight_command, "flight_pipeline", build_example_flights)
    monkeypatch.setattr(final_command, "final_pipeline", build_example_final_panel)
    monkeypatch.setattr(exit_command, "read_flights_workbook", read_example_flights)
    monkeypatch.setattr(exit_command, "match_flights_exit", match_example_exits)


@pytest.fixture
def default_command_contracts() -> dict[str, dict[str, object]]:
    path = Path(__file__).parent.joinpath("contracts", "dataset_entry_defaults.json")
    return json.loads(path.read_text())


@pytest.mark.usefixtures("default_command_dependencies")
@pytest.mark.parametrize(
    ("name", "run"),
    [
        pytest.param("flights_pipeline", flight_command.main, id="flights"),
        pytest.param("final_pipeline", final_command.main, id="final"),
        pytest.param("identify_exits", exit_command.main, id="exits"),
    ],
)
def test_dataset_entry_default_effects_match_phase_zero(
    name: str,
    run: Callable[[Sequence[str] | None], int],
    default_command_contracts: dict[str, dict[str, object]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run([])
    captured = capsys.readouterr()
    assert {
        "exit_code": code,
        "stdout": captured.out,
        "stderr": captured.err,
    } == default_command_contracts[name]
