"""Imports point one way: cleaning, then models, then the packages built on them."""

import ast
from pathlib import Path

import pytest

import airline_research

PACKAGE_ROOT = Path(airline_research.__file__).parent
OLD_PACKAGES = ("route_exits", "ulcc", "business_model", "dataset_builder")
BUILT_ON_MODELS = (*OLD_PACKAGES, "visualizations")
FORBIDDEN = {"cleaning": ("models", *BUILT_ON_MODELS), "models": BUILT_ON_MODELS}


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
    layer = package.split(".")[1]
    targets = [f"airline_research.{name}" for name in FORBIDDEN[layer]]
    return [
        name
        for name in imported_names(source, package)
        if any(name == target or name.startswith(f"{target}.") for target in targets)
    ]


@pytest.mark.parametrize(("layer", "least_sources"), [("cleaning", 10), ("models", 4)])
def test_layer_does_not_import_the_packages_built_on_it(layer, least_sources):
    sources = sorted((PACKAGE_ROOT / layer).rglob("*.py"))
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

    assert len(sources) >= least_sources
    assert offenders == {}


@pytest.mark.parametrize(
    "statement",
    [
        "import airline_research.ulcc",
        "import airline_research.route_exits.data as data",
        "from airline_research import business_model",
        "from airline_research.dataset_builder.final_pipeline import final_pipeline",
        "from ...ulcc import analysis",
        "from ... import route_exits",
        "def load():\n    from ...business_model.domain import x",
        "from ...models.route_exits import identify_exit_episodes",
        "from ...visualizations.route_exits import reporting",
    ],
)
def test_forbidden_import_is_found(statement):
    assert forbidden_imports(statement, "airline_research.cleaning.thesis_construction")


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
    assert forbidden_imports(statement, "airline_research.cleaning.thesis_construction") == []


@pytest.mark.parametrize(
    "statement",
    [
        "import airline_research.route_exits.data",
        "from airline_research import business_model",
        "from ... import ulcc",
        "from ...dataset_builder import identify_exits",
        "from ...visualizations.route_exits.reporting import write_text_report",
    ],
)
def test_forbidden_import_from_models_is_found(statement):
    assert forbidden_imports(statement, "airline_research.models.route_exits")


@pytest.mark.parametrize(
    "statement",
    [
        "from ...cleaning.route_exits import KNOWN_CARRIER_NAMES",
        "from .domain import CarrierLevel",
        "from ..route_exits import identify_exit_episodes",
    ],
)
def test_allowed_import_from_models_passes(statement):
    assert forbidden_imports(statement, "airline_research.models.route_exits") == []
