import ast
import importlib
import importlib.util
import pkgutil
from collections.abc import Iterator
from pathlib import Path

import pytest

import airline_research
from airline_research.dataset_builder import (
    assign_carrier_category,
    final_pipeline,
    flights_pipeline,
    identify_exits,
)
from airline_research.dataset_builder.commands import domain
from airline_research.util import paths

REPO_ROOT = next(
    parent for parent in Path(__file__).resolve().parents if (parent / "pyproject.toml").is_file()
)


def modules_under_package() -> Iterator[str]:
    for info in pkgutil.walk_packages(airline_research.__path__, "airline_research."):
        yield info.name


def test_every_package_module_imports() -> None:
    names = list(modules_under_package())

    assert len(names) > 50
    for name in names:
        importlib.import_module(name)


@pytest.mark.parametrize("script", sorted(path.name for path in REPO_ROOT.glob("*.py")))
def test_every_root_script_imports(script: str) -> None:
    spec = importlib.util.spec_from_file_location(f"root_script_{script[:-3]}", REPO_ROOT / script)
    assert spec is not None
    assert spec.loader is not None

    spec.loader.exec_module(importlib.util.module_from_spec(spec))


def test_root_scripts_are_present() -> None:
    assert {path.name for path in REPO_ROOT.glob("*.py")} >= {
        "build_airport_locations.py",
        "collect_airline_business_model_data.py",
        "expand_ulcc_dataset.py",
        "identify_airline_route_exits.py",
        "match_ulcc_controls.py",
        "run_ulcc_robustness_checks.py",
        "score_airline_business_models.py",
    }


def test_repo_root_is_the_directory_holding_pyproject() -> None:
    assert (REPO_ROOT / "pyproject.toml").is_file()
    assert REPO_ROOT / "src" / "airline_research" == Path(airline_research.__file__).parent
    resolved = {
        "identify_exits": identify_exits.PROJECT_ROOT,
        "assign_carrier_category": assign_carrier_category.PROJECT_ROOT,
        "flights_pipeline": flights_pipeline.PROJECT_ROOT,
        "final_pipeline": final_pipeline.PROJECT_ROOT,
        "commands.domain": domain.PROJECT_ROOT,
        "util.paths": paths.default_project_root(),
    }

    assert {name: root.resolve() for name, root in resolved.items()} == {
        name: REPO_ROOT for name in resolved
    }


def test_ingestion_packages_do_not_count_directory_levels() -> None:
    ingestion = Path(airline_research.__file__).parent / "ingestion"
    sources = list(ingestion.rglob("*.py"))
    offenders = [
        str(path.relative_to(ingestion))
        for path in sources
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Attribute) and node.attr == "parents"
    ]

    assert len(sources) > 10
    assert offenders == []
