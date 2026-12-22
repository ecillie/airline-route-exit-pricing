import ast
import importlib
import importlib.util
import json
import pkgutil
from collections.abc import Iterator
from dataclasses import fields
from importlib import resources
from pathlib import Path
from typing import Any, Self

import pytest

import airline_research
from airline_research.dataset_builder import (
    assign_carrier_category,
    final_pipeline,
    flights_pipeline,
    identify_exits,
)
from airline_research.dataset_builder.commands import domain
from airline_research.ingestion.common.form_catalog import form_specs
from airline_research.ingestion.common.gathering import cache, summaries
from airline_research.ingestion.common.gathering.acquisition import (
    FormArchiveRecipe,
    RawSourceDependencies,
    acquire_raw_source,
)
from airline_research.ingestion.common.gathering.acquisition_adapter import (
    default_raw_source_dependencies,
)
from airline_research.util import paths

REPO_ROOT = next(
    parent for parent in Path(__file__).resolve().parents if (parent / "pyproject.toml").is_file()
)

FORM_YEARS = range(2021, 2026)
EXPECTED_SOURCES = sorted(
    [
        f"data/raw/business_model/{key}/Schedule_{key.upper()}_{year}.zip"
        for key in ("b43", "p10", "p12", "p6")
        for year in FORM_YEARS
    ]
    + ["data/reference/bts_master_coordinate.zip"]
)


class FakeSession:
    def __init__(self) -> None:
        self.headers: dict[str, str] = {}

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None


def fake_dependencies(calls: list[tuple[Any, ...]]) -> RawSourceDependencies:
    def form(session: object, key: str, destination: Path, **kwargs: Any) -> str:
        calls.append(("form", key, destination.name, kwargs))
        return "downloaded"

    def master(destination: Path, *, refresh: bool) -> str:
        calls.append(("master", destination.name, refresh))
        return "downloaded"

    return RawSourceDependencies(
        open_session=FakeSession,  # type: ignore[arg-type]
        master=master,
        form=form,
        form_recipes=tuple(
            FormArchiveRecipe(key=spec.key, filename=spec.filename, monthly=spec.monthly)
            for spec in form_specs()
        ),
    )


def test_sources_inventory_lists_only_form_41_and_master_entries() -> None:
    text = resources.files("airline_research.ingestion.common.gathering").joinpath("sources.json")
    entries = json.loads(text.read_text())

    assert sorted(entry["path"] for entry in entries) == EXPECTED_SOURCES
    assert all(set(entry) == {"path", "bytes", "sha256"} for entry in entries)


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("Schedule_P12_2023.zip", "p12"),
        ("Schedule_P6_2021.zip", "p6"),
        ("Schedule_P10_2025.zip", "p10"),
        ("Schedule_B43_2022.zip", "b43"),
    ],
)
def test_form_41_archives_route_to_the_form_downloader(name: str, key: str) -> None:
    calls: list[tuple[Any, ...]] = []
    destination = Path("out") / name

    acquire_raw_source(Path("data/raw/x") / name, destination, fake_dependencies(calls))

    year = int(name.removesuffix(".zip").rsplit("_", 1)[1])
    assert calls == [("form", key, name, {"year": year, "month": None, "force": True})]


def test_master_coordinate_routes_to_the_master_downloader() -> None:
    calls: list[tuple[Any, ...]] = []

    acquire_raw_source(
        Path("data/reference/bts_master_coordinate.zip"),
        Path("out/bts_master_coordinate.zip"),
        fake_dependencies(calls),
    )

    assert calls == [("master", "bts_master_coordinate.zip", True)]


@pytest.mark.parametrize(
    "name",
    [
        "DB1BMarket_2021Q1.zip",
        "T100_Domestic_Segment_2021.zip",
        "Marketing_Carrier_On_Time_2021_1.zip",
        "Marketing_Carrier_On_Time_Full_2021_1.zip",
    ],
)
def test_retired_bts_names_have_no_recipe(name: str) -> None:
    calls: list[tuple[Any, ...]] = []

    with pytest.raises(FileNotFoundError, match="No official download recipe"):
        acquire_raw_source(Path("data/raw/x") / name, Path("out") / name, fake_dependencies(calls))

    assert calls == []


def test_default_dependencies_carry_only_surviving_sources() -> None:
    dependencies = default_raw_source_dependencies()

    assert {field.name for field in fields(RawSourceDependencies)} == {
        "open_session",
        "master",
        "form",
        "form_recipes",
    }
    assert sorted(recipe.key for recipe in dependencies.form_recipes) == [
        "b43",
        "p10",
        "p12",
        "p6",
    ]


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
    assert len(list(REPO_ROOT.glob("*.py"))) >= 8


def test_repo_root_is_the_directory_holding_pyproject() -> None:
    assert (REPO_ROOT / "pyproject.toml").is_file()
    assert REPO_ROOT / "src" / "airline_research" == Path(airline_research.__file__).parent
    resolved = {
        "cache": cache.ROOT,
        "summaries": summaries._CODE_ROOT,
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


def test_new_ingestion_packages_do_not_count_directory_levels() -> None:
    ingestion = Path(airline_research.__file__).parent / "ingestion"
    sources = [
        path
        for path in ingestion.rglob("*.py")
        if "gathering" not in path.relative_to(ingestion).parts
    ]
    offenders = [
        str(path.relative_to(ingestion))
        for path in sources
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Attribute) and node.attr == "parents"
    ]

    assert len(sources) > 10
    assert offenders == []
