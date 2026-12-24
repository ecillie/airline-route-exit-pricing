"""Cleaning is the lower layer: the packages built on it import it, never the reverse."""

import ast
from pathlib import Path

import pytest

import airline_research

PACKAGE_ROOT = Path(airline_research.__file__).parent
FORBIDDEN = tuple(
    f"airline_research.{name}"
    for name in ("route_exits", "ulcc", "business_model", "dataset_builder")
)


def imported_names(source: str, package: str) -> list[str]:
    """Every absolute dotted name ``source`` imports, for a module living in ``package``."""
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parents = package.split(".")
                parents = parents[: len(parents) - node.level + 1]
                base = ".".join([*parents, base] if base else parents)
            # ``from a import b`` may import the submodule ``a.b``.
            names += [f"{base}.{alias.name}" for alias in node.names]
    return names


def forbidden_imports(source: str, package: str) -> list[str]:
    return [
        name
        for name in imported_names(source, package)
        if any(name == target or name.startswith(f"{target}.") for target in FORBIDDEN)
    ]


def test_cleaning_does_not_import_the_packages_built_on_it():
    sources = sorted((PACKAGE_ROOT / "cleaning").rglob("*.py"))
    offenders = {
        str(path.relative_to(PACKAGE_ROOT)): found
        for path in sources
        if (
            found := forbidden_imports(
                path.read_text(),
                ".".join(["airline_research", *path.relative_to(PACKAGE_ROOT).parent.parts]),
            )
        )
    }

    assert len(sources) > 9
    assert offenders == {}


@pytest.mark.parametrize(
    "statement",
    [
        "import airline_research.ulcc",
        "import airline_research.route_exits.data as data",
        "from airline_research import business_model",
        "from airline_research.dataset_builder.flights_pipeline import flight_pipeline",
        "from ...ulcc import analysis",
        "from ... import route_exits",
        "def load():\n    from ...business_model.domain import x",
    ],
)
def test_forbidden_import_is_found(statement):
    assert forbidden_imports(statement, "airline_research.cleaning.flights")


@pytest.mark.parametrize(
    "statement",
    [
        "from ...util.paths import cleaned_dir",
        "from ..t100 import load_t100",
        "from . import ulcc",
        "import airline_research.ulcc_extra",
    ],
)
def test_allowed_import_passes(statement):
    assert forbidden_imports(statement, "airline_research.cleaning.flights") == []
