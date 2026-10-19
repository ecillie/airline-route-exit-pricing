"""Project roots follow the checkout or the installed command's directory."""

from dataclasses import dataclass
from pathlib import Path

import pytest

from airline_research import paths
from airline_research.airports.source_service import discover_airport_inputs
from airline_research.dataset_builder.commands.domain import FinalBuildOptions
from airline_research.gathering import cache
from airline_research.paths import resolve_project_root


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectPathScenario:
    checkout_package: Path
    installed_package: Path
    working_directory: Path
    checkout_root: Path


@dataclass(slots=True, kw_only=True, frozen=True)
class InstalledAirportDiscoveryScenario:
    input_root: Path
    source: Path
    cached: Path


@pytest.fixture
def project_path_scenario(tmp_path: Path) -> ProjectPathScenario:
    checkout_root = tmp_path.joinpath("checkout")
    checkout_package = checkout_root.joinpath("src", "airline_research")
    checkout_package.mkdir(parents=True)
    checkout_root.joinpath("pyproject.toml").write_text("")
    installed_package = tmp_path.joinpath("venv", "site-packages", "airline_research")
    installed_package.mkdir(parents=True)
    working_directory = tmp_path.joinpath("research")
    working_directory.mkdir()
    return ProjectPathScenario(
        checkout_package=checkout_package,
        installed_package=installed_package,
        working_directory=working_directory,
        checkout_root=checkout_root,
    )


@pytest.fixture
def installed_airport_discovery(
    project_path_scenario: ProjectPathScenario, monkeypatch: pytest.MonkeyPatch
) -> InstalledAirportDiscoveryScenario:
    working_directory = project_path_scenario.working_directory
    source = working_directory.joinpath("data", "raw", "airport.csv")
    cached = working_directory.joinpath("data", "parquet", "cached.csv")
    source.parent.mkdir(parents=True)
    cached.parent.mkdir(parents=True)
    source.write_text("ORIGIN\nAAA\n")
    cached.write_text("ORIGIN\nZZZ\n")
    monkeypatch.setattr(
        paths,
        "__file__",
        str(project_path_scenario.installed_package.joinpath("paths.py")),
    )
    monkeypatch.setattr(cache, "is_checkout_package", bool)
    monkeypatch.chdir(working_directory)
    return InstalledAirportDiscoveryScenario(
        input_root=working_directory,
        source=source,
        cached=cached,
    )


def test_project_root_tracks_checkout_and_installed_command(
    project_path_scenario: ProjectPathScenario,
) -> None:
    assert (
        resolve_project_root(
            project_path_scenario.checkout_package,
            project_path_scenario.working_directory,
        )
        == project_path_scenario.checkout_root
    )
    assert (
        resolve_project_root(
            project_path_scenario.installed_package,
            project_path_scenario.working_directory,
        )
        == project_path_scenario.working_directory
    )


def test_installed_library_defaults_use_working_directory(
    project_path_scenario: ProjectPathScenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        paths,
        "__file__",
        str(project_path_scenario.installed_package.joinpath("paths.py")),
    )
    monkeypatch.chdir(project_path_scenario.working_directory)
    options = FinalBuildOptions()
    historical_default = project_path_scenario.installed_package.parent.joinpath(
        "lib", "output", "initial_flights.xlsx"
    )

    assert options.raw_data_dir == project_path_scenario.working_directory.joinpath(
        "data", "raw"
    )
    assert options.output_path == project_path_scenario.working_directory.joinpath(
        "output", "initial_flights.xlsx"
    )
    assert (
        paths.resolve_legacy_default_path(
            historical_default, historical_default, "output", "initial_flights.xlsx"
        )
        == options.output_path
    )
    gathering_paths = cache.legacy_source_paths().paths
    assert gathering_paths.root == project_path_scenario.working_directory
    assert gathering_paths.raw_root == project_path_scenario.working_directory.joinpath(
        "data", "raw"
    )
    assert cache.lease_lifecycle().cache_root == (
        project_path_scenario.working_directory.joinpath("data", "parquet")
    )


def test_installed_airport_discovery_excludes_cache(
    installed_airport_discovery: InstalledAirportDiscoveryScenario,
) -> None:
    discovered = discover_airport_inputs((installed_airport_discovery.input_root,))

    assert installed_airport_discovery.source in discovered
    assert installed_airport_discovery.cached not in discovered
