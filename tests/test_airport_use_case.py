from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import pytest

from airline_research.airports.domain import AirportLocationOptions
from airline_research.airports.policy import AirportChunkPolicy
from airline_research.airports.use_cases import (
    AirportDependencies,
    run_airport_location_analysis,
)

type AirportCase = tuple[AirportLocationOptions, AirportDependencies, pd.DataFrame, list[str]]


@pytest.fixture
def airport_case(tmp_path: Path) -> AirportCase:
    source = tmp_path / "source.csv"
    master_cache = tmp_path / "master.zip"
    options = AirportLocationOptions(inputs=(source,), master_cache=master_cache, chunksize=7)
    observed = pd.DataFrame({"input_airport_code": ["AAA"]})
    master = pd.DataFrame({"AIRPORT": ["AAA"]})
    airports = pd.DataFrame({"airport_code": ["AAA"]})
    calls: list[str] = []

    def discover(inputs: Sequence[Path]) -> list[Path]:
        assert inputs == (source,)
        calls.append("discover")
        return [source]

    def download(destination: Path, *, refresh: bool = False) -> str:
        assert destination == master_cache
        assert refresh is False
        calls.append("download")
        return "reused"

    def collect(files: list[Path], *, chunksize: int) -> tuple[pd.DataFrame, int]:
        assert files == [source]
        assert chunksize == 7
        calls.append("collect")
        return observed, 2

    def load(path: Path) -> pd.DataFrame:
        assert path == master_cache
        calls.append("load")
        return master

    def mtime(path: Path) -> float:
        assert path == master_cache
        calls.append("mtime")
        return 0.0

    def build(
        actual_observed: pd.DataFrame, actual_master: pd.DataFrame, *, retrieved_at: str
    ) -> pd.DataFrame:
        assert actual_observed is observed
        assert actual_master is master
        assert retrieved_at == "1970-01-01T00:00:00+00:00"
        calls.append("build")
        return airports

    def report_discovery(count: int) -> None:
        assert count == 1
        calls.append("report_discovery")

    def report_master(action: str, path: Path) -> None:
        assert action == "reused"
        assert path == master_cache
        calls.append("report_master")

    dependencies = AirportDependencies(
        discover=discover,
        download_master=download,
        collect=collect,
        load_master=load,
        source_mtime=mtime,
        build_dimension=build,
        report_discovery=report_discovery,
        report_master=report_master,
    )
    return options, dependencies, airports, calls


def test_airport_use_case_preserves_progress_and_source_time(airport_case: AirportCase) -> None:
    options, dependencies, airports, calls = airport_case
    actual, file_count, rows_scanned, action = run_airport_location_analysis(options, dependencies)
    assert actual is airports
    assert (file_count, rows_scanned, action) == (1, 2, "reused")
    assert calls == [
        "discover",
        "report_discovery",
        "download",
        "report_master",
        "collect",
        "load",
        "mtime",
        "build",
    ]


@pytest.mark.parametrize(
    ("chunksize", "valid"),
    [
        pytest.param(0, False, id="zero"),
        pytest.param(1, True, id="minimum"),
    ],
)
def test_airport_chunk_policy(chunksize: int, valid: bool) -> None:
    violation = AirportChunkPolicy(
        options=AirportLocationOptions(chunksize=chunksize)
    ).find_violation()
    assert (violation is None) == valid
    if violation is not None:
        assert str(violation) == "--chunksize must be positive."
