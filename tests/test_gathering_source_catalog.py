"""Source discovery from injected inventory and stored generation markers."""

import json
from pathlib import Path

import pytest

from airline_research.gathering import cache
from airline_research.gathering.domain import GatheringPaths
from airline_research.gathering.services import SourceCatalog, SourcePathService
from airline_research.gathering.source_adapter import GatheringSourceStore
from airline_research.shared_io.domain import TableReaderOptions
from airline_research.shared_io.services import discover_source_files


class TestSourceCatalog:
    @pytest.fixture
    def catalog(self, tmp_path: Path) -> SourceCatalog:
        inventory = json.dumps(
            [
                {"path": "data/raw/period/source.zip"},
                {"path": "data/raw/period/other.zip"},
            ]
        )

        def read_inventory() -> str:
            return inventory

        return SourceCatalog(
            root=tmp_path,
            cache_root=tmp_path / "data/parquet",
            read_inventory=read_inventory,
        )

    def test_inventory_and_markers_share_directory_selection(
        self, catalog: SourceCatalog
    ) -> None:
        folder = catalog.cache_root / "data/raw/period/source"
        folder.mkdir(parents=True)
        (folder / "current.json").write_text(
            json.dumps({"source_path": "data/raw/period/new.zip"})
        )
        malformed = catalog.cache_root / "data/raw/period/malformed"
        malformed.mkdir(parents=True)
        (malformed / "current.json").write_text("{")

        assert catalog.registered(catalog.root / "data/raw/period") == [
            catalog.root / "data/raw/period/new.zip",
            catalog.root / "data/raw/period/other.zip",
            catalog.root / "data/raw/period/source.zip",
        ]
        assert catalog.registered(catalog.root / "data/raw/other") == []
        assert catalog.registered(catalog.root / "outside") == []

    def test_invalid_inventory_is_not_silenced(self, catalog: SourceCatalog) -> None:
        broken = SourceCatalog(
            root=catalog.root,
            cache_root=catalog.cache_root,
            read_inventory="{".__str__,
        )
        with pytest.raises(json.JSONDecodeError):
            broken.registered(catalog.root / "data")

    def test_default_reader_uses_package_resource(self) -> None:
        expected = Path(cache.__file__).with_name("sources.json").read_text()
        assert cache._read_source_inventory() == expected


class TestSourcePathService:
    @pytest.fixture
    def paths(self, tmp_path: Path) -> SourcePathService:
        root = tmp_path.joinpath("external-project")
        root.mkdir()
        source = root.joinpath("data/raw/db1b/DB1BMarket_2021Q1.zip")
        source.parent.mkdir(parents=True)
        inventory = json.dumps([{"path": str(source.relative_to(root))}])

        def read_inventory() -> str:
            return inventory

        return SourcePathService(
            paths=GatheringPaths(
                root=root,
                raw_root=root.joinpath("data/raw"),
                cache_root=root.joinpath("data/parquet"),
            ),
            read_inventory=read_inventory,
        )

    @pytest.fixture
    def adapter(self, paths: SourcePathService) -> GatheringSourceStore:
        return GatheringSourceStore(paths=paths, read_source_chunks=cache.read_chunks)

    def test_shared_reader_discovers_external_root(
        self, adapter: GatheringSourceStore, paths: SourcePathService
    ) -> None:
        source = paths.paths.raw_root.joinpath("db1b/DB1BMarket_2021Q1.zip")

        assert adapter.cache_root == paths.paths.cache_root
        assert adapter.managed(source)
        assert discover_source_files(
            [paths.paths.raw_root],
            label="source",
            store=adapter,
            options=TableReaderOptions(),
        ) == [source]

    def test_external_root_drives_selection_and_store_paths(
        self, paths: SourcePathService, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        outside = tmp_path.joinpath("elsewhere")
        outside.mkdir()
        monkeypatch.chdir(outside)
        source = paths.paths.raw_root.joinpath("db1b/DB1BMarket_2021Q1.zip")
        bundle = paths.paths.cache_root.joinpath("data/raw/db1b/DB1BMarket_2021Q1")

        assert paths.managed(source)
        assert (
            paths.paths.source_identity(source) == "data/raw/db1b/DB1BMarket_2021Q1.zip"
        )
        assert paths.paths.build_lock == paths.paths.cache_root.joinpath(".build.lock")
        assert paths.registered(paths.paths.raw_root) == [source]
        assert paths.bundle(source) == bundle
        assert cache.generation_store_with_paths(paths).resolve_bundle(source) == bundle
        retention = cache.retention_store_with_paths(paths)
        assert retention.root == paths.paths.root
        assert retention.cache_root == paths.paths.cache_root
        assert retention.managed(source)

    def test_external_bundle_rejects_cache_symlink(
        self, paths: SourcePathService, tmp_path: Path
    ) -> None:
        target = tmp_path.joinpath("outside-cache")
        target.mkdir()
        paths.paths.cache_root.parent.mkdir(parents=True, exist_ok=True)
        paths.paths.cache_root.symlink_to(target, target_is_directory=True)
        source = paths.paths.raw_root.joinpath("db1b/DB1BMarket_2021Q1.zip")

        with pytest.raises(ValueError, match="Storage symlinks"):
            paths.bundle(source)
