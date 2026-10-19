"""Storage operations stay within injected project and cache roots."""

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.gathering import cache, storage, store
from airline_research.gathering.domain import GatheringPaths
from airline_research.gathering.services import LeaseLifecycle, SourcePathService


@dataclass(slots=True, kw_only=True, frozen=True)
class StorageCase:
    services: storage.StorageServices
    source: Path
    view: Path
    staging: Path


class TestStorageServices:
    @pytest.fixture
    def case(self, tmp_path: Path) -> StorageCase:
        root = tmp_path.joinpath("external-project")
        paths = GatheringPaths(
            root=root,
            raw_root=root.joinpath("data", "raw"),
            cache_root=root.joinpath("data", "parquet"),
        )

        def read_inventory() -> str:
            return "[]"

        sources = SourcePathService(paths=paths, read_inventory=read_inventory)
        source = paths.raw_root.joinpath("db1b", "DB1BMarket_2021Q1.zip")
        generation = sources.bundle(source).joinpath("generation_" + "a" * 32)
        view = generation.joinpath("view_" + "b" * 24)
        view.mkdir(parents=True)
        generation.joinpath("manifest.json").write_text("{}")
        view.joinpath("manifest.json").write_text(
            json.dumps({"summary_identity": {"name": "external-summary"}})
        )
        view.joinpath("part_00000.parquet").write_bytes(b"part")
        staging = generation.joinpath(".view_abandoned")
        staging.write_bytes(b"old")
        output = root.joinpath("output", "result.txt")
        output.parent.mkdir()
        output.write_bytes(b"done")
        lifecycle = LeaseLifecycle(
            state=threading.local(),
            cache_root=paths.cache_root,
            lock_factory=cache._lock,
            process_id=os.getpid,
        )
        return StorageCase(
            services=storage.StorageServices(
                paths=paths,
                lifecycle=lifecycle,
                generations=cache.generation_store_with_paths(sources),
                retention=cache.retention_store_with_paths(sources),
                reserve_bytes=123,
            ),
            source=source,
            view=view,
            staging=staging,
        )

    def test_external_root_accounts_only_injected_paths(
        self, case: StorageCase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        outside = tmp_path.joinpath("elsewhere")
        outside.mkdir()
        monkeypatch.chdir(outside)

        result = storage.report_with_services(case.services, verify=True)

        assert result["total_cache_bytes"] == storage.tree_bytes(
            case.services.paths.cache_root
        )
        assert result["sources"][0]["source"] == case.services.paths.source_identity(
            case.source
        )
        assert result["sources"][0]["generations"][0]["valid"] is False
        assert result["prepared_summaries"]["entries"][0]["path"] == str(
            case.view.relative_to(case.services.paths.cache_root)
        )
        assert result["separate"]["exports_bytes"] == 4
        assert result["capacity"]["reserve_bytes"] == 123
        assert result["checksums_verified"] is True

    def test_external_root_maintenance_preserves_generation(
        self, case: StorageCase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        policy = case.services.paths.cache_root.joinpath("policy.json")

        dry_run = storage.maintain_with_services(
            case.services, budget=0, clear_views=True
        )
        assert dry_run["views_removed"][0]["path"] == str(
            case.view.relative_to(case.services.paths.cache_root)
        )
        assert dry_run["abandoned_removed"][0]["path"] == str(
            case.staging.relative_to(case.services.paths.cache_root)
        )
        assert case.view.exists()
        assert case.staging.exists()
        assert not policy.exists()

        applied = storage.maintain_with_services(
            case.services, budget=0, clear_views=True, dry_run=False
        )
        assert applied["dry_run"] is False
        assert not case.view.exists()
        assert not case.staging.exists()
        assert case.view.parent.joinpath("manifest.json").exists()
        assert case.services.retention.view_budget() == 0
        assert (
            case.services.paths.root.joinpath("output", "result.txt").read_bytes()
            == b"done"
        )

    @pytest.fixture
    def valid_case(self, case: StorageCase) -> StorageCase:
        generation = case.view.parent
        member = generation.joinpath("member_000.parquet")
        pq.write_table(pa.table({"field": ["value"]}), member)
        stat = member.stat()
        store.write_json(
            generation.joinpath("manifest.json"),
            {
                "version": 1,
                "source_path": case.services.paths.source_identity(case.source),
                "source_verified": True,
                "source_sha256": "retained",
                "members": [
                    {
                        "file": member.name,
                        "bytes": stat.st_size,
                        "mtime_ns": stat.st_mtime_ns,
                        "sha256": cache.sha256(member),
                        "rows": 1,
                        "columns": ["field"],
                    }
                ],
            },
        )
        return case

    def test_external_root_recovery_publishes_retained_generation(
        self, valid_case: StorageCase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        generation = valid_case.view.parent

        recovered = storage.recover_with_services(
            valid_case.services, valid_case.source, generation.name
        )

        assert recovered["source"] == valid_case.services.paths.source_identity(
            valid_case.source
        )
        assert recovered["generation"] == generation.name
        assert recovered["verified"] is True
        assert valid_case.services.generations.existing(valid_case.source) is not None
