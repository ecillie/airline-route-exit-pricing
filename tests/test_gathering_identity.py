"""Code identities bind on first use without source reads during import."""

import importlib
import runpy
import shutil
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from airline_research.gathering import summaries


@dataclass(slots=True, kw_only=True, frozen=True)
class AlternatePackageCase:
    package_name: str
    package_root: Path
    source_inventory: Path
    source_csv: Path


@pytest.fixture
def alternate_gathering_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AlternatePackageCase:
    namespace = tmp_path / "alternate_root"
    namespace.mkdir()
    namespace.joinpath("__init__.py").write_text("")
    source_root = Path(__file__).resolve().parents[1] / "src/airline_research"
    for concept in ("gathering", "shared_io"):
        shutil.copytree(
            source_root / concept,
            namespace / concept,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    shutil.copy2(source_root / "paths.py", namespace / "paths.py")
    source_inventory = namespace / "gathering/sources.json"
    source_inventory.write_text(source_inventory.read_text() + "\n")
    shutil.copy2(source_root / "bts.py", namespace / "bts.py")
    source_csv = tmp_path / "records.csv"
    source_csv.write_text("Code,Value\nA,1\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    return AlternatePackageCase(
        package_name="alternate_root",
        package_root=namespace,
        source_inventory=source_inventory,
        source_csv=source_csv,
    )


def test_gathering_and_reader_use_loaded_package_name(
    alternate_gathering_package: AlternatePackageCase,
) -> None:
    cache = importlib.import_module(
        f"{alternate_gathering_package.package_name}.gathering.cache"
    )
    bts = importlib.import_module(f"{alternate_gathering_package.package_name}.bts")
    summaries = importlib.import_module(
        f"{alternate_gathering_package.package_name}.gathering.summaries"
    )
    chunks = list(bts.read_table_chunks(alternate_gathering_package.source_csv))
    original_code = summaries._loaded_code_sha256()
    copied_bts = alternate_gathering_package.package_root / "bts.py"
    copied_bts.write_bytes(copied_bts.read_bytes() + b"\n")
    summaries._loaded_code_sha256.cache_clear()

    assert (
        cache._read_source_inventory()
        == alternate_gathering_package.source_inventory.read_text()
    )
    assert len(cache._reader_code_sha256()) == 64
    assert summaries._loaded_code_sha256() != original_code
    pd.testing.assert_frame_equal(
        chunks[0], pd.DataFrame({"Code": ["A"], "Value": [1]})
    )


@pytest.fixture
def installed_code_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[Path, None, None]:
    source = tmp_path / "src/airline_research/gathering/summaries.py"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"first revision")
    monkeypatch.setattr(summaries, "_CODE_ROOT", tmp_path)
    monkeypatch.setattr(summaries, "_PACKAGE_ROOT", tmp_path / "src/airline_research")
    summaries._loaded_code_sha256.cache_clear()
    yield source
    summaries._loaded_code_sha256.cache_clear()


def test_code_identity_tracks_package_and_optional_root_script(
    installed_code_tree: Path,
) -> None:
    first = summaries._loaded_code_sha256()
    installed_code_tree.write_bytes(b"second revision")
    summaries._loaded_code_sha256.cache_clear()
    second = summaries._loaded_code_sha256()
    airport_script = installed_code_tree.parents[3] / "build_airport_locations.py"
    airport_script.write_bytes(b"airport revision")
    summaries._loaded_code_sha256.cache_clear()

    assert first != second
    assert second != summaries._loaded_code_sha256()


@pytest.mark.parametrize(
    ("module_name", "identity_function"),
    [
        pytest.param("cache", "_reader_identity", id="reader"),
        pytest.param("summaries", "_loaded_code_sha256", id="summary"),
    ],
)
def test_code_identity_is_lazy_and_stable(
    module_name: str,
    identity_function: str,
) -> None:
    module_path = (
        Path(__file__).resolve().parents[1]
        / "src/airline_research/gathering"
        / f"{module_name}.py"
    )
    store_path = module_path.with_name("store.py")
    schemas_path = module_path.with_name("schemas.py")
    reads: list[Path] = []
    original_read_bytes = Path.read_bytes

    def track_read_bytes(path: Path) -> bytes:
        if path == module_path or (
            module_name == "cache" and path in (schemas_path, store_path)
        ):
            reads.append(path)
        return original_read_bytes(path)

    with patch.object(Path, "read_bytes", track_read_bytes):
        module = runpy.run_path(
            str(module_path),
            run_name=f"airline_research.gathering.{module_name}",
        )
        assert reads == []
        identity = module[identity_function]
        first = identity()
        second = identity()

    assert first == second
    expected_reads = (
        [module_path, schemas_path, store_path]
        if module_name == "cache"
        else [module_path]
    )
    assert reads == expected_reads


@pytest.mark.parametrize(
    "filename",
    [
        pytest.param("store.py", id="store"),
        pytest.param("schemas.py", id="schemas"),
    ],
)
def test_dependency_code_change_invalidates_reader_identity(filename: str) -> None:
    cache_path = (
        Path(__file__).resolve().parents[1] / "src/airline_research/gathering/cache.py"
    )
    dependency_path = cache_path.with_name(filename)
    original_read_bytes = Path.read_bytes

    def changed_dependency_bytes(path: Path) -> bytes:
        content = original_read_bytes(path)
        return content + b"\nrevision" if path == dependency_path else content

    first = runpy.run_path(str(cache_path), run_name="airline_research.gathering.cache")
    with patch.object(Path, "read_bytes", changed_dependency_bytes):
        second = runpy.run_path(
            str(cache_path), run_name="airline_research.gathering.cache"
        )
        changed = second["_reader_identity"]()

    assert first["_reader_identity"]()["reader_code"] != changed["reader_code"]
