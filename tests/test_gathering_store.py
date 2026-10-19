"""Gathering filesystem operations preserve member and lock boundaries."""

import json
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from airline_research.gathering import cache, store


@dataclass(slots=True, kw_only=True, frozen=True)
class GenerationCase:
    repository: store.GenerationStore
    source: Path
    generation: Path


class TestGatheringStore:
    @pytest.mark.parametrize(
        "name",
        [
            pytest.param("", id="empty"),
            pytest.param(".", id="dot"),
            pytest.param("..", id="parent"),
            pytest.param("../escape", id="traversal"),
            pytest.param("folder/member", id="nested"),
        ],
    )
    def test_member_names_cannot_escape(self, tmp_path: Path, name: str) -> None:
        with pytest.raises(ValueError, match="Invalid storage member name"):
            store.local_file(tmp_path, name)

    def test_member_symlinks_are_rejected(self, tmp_path: Path) -> None:
        outside = tmp_path / "outside"
        outside.write_text("protected")
        directory = tmp_path / "directory"
        directory.mkdir()
        (directory / "linked").symlink_to(outside)
        with pytest.raises(ValueError, match="Storage symlinks are not supported"):
            store.local_file(directory, "linked")
        directory_link = tmp_path / "directory_link"
        directory_link.symlink_to(directory, target_is_directory=True)
        with pytest.raises(ValueError, match="Storage symlinks are not supported"):
            store.local_file(directory_link, "new")

    def test_compatibility_alias_and_json_wire_format(self, tmp_path: Path) -> None:
        assert cache._local_file is store.local_file
        path = store.local_file(tmp_path, "record.json")
        store.write_json(path, {"number": 1})
        assert path.read_text() == json.dumps({"number": 1}, indent=2) + "\n"
        assert cache._json is store.write_json

    def test_nonblocking_lock_releases_after_exit(self, tmp_path: Path) -> None:
        path = tmp_path / "resource.lock"
        with store.file_lock(path):
            with pytest.raises(BlockingIOError):
                with store.file_lock(path, blocking=False):
                    pass
        with store.file_lock(path, blocking=False):
            assert path.is_file()


class TestGenerationStore:
    @pytest.fixture
    def case(self, tmp_path: Path) -> GenerationCase:
        source = tmp_path / "data/raw/source.zip"
        generation = tmp_path / "cache" / ("generation_" + "a" * 32)
        generation.mkdir(parents=True)
        member = generation / "member_000.parquet"
        pq.write_table(pa.table({"field": ["value"]}), member)
        stat = member.stat()
        store.write_json(
            generation / "manifest.json",
            {
                "version": 1,
                "source_path": "data/raw/source.zip",
                "source_verified": True,
                "source_sha256": "original",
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

        def resolve_bundle(path: Path) -> Path:
            assert path == source
            return generation.parent

        return GenerationCase(
            repository=store.GenerationStore(
                root=tmp_path,
                version=1,
                resolve_bundle=resolve_bundle,
                sha256=cache.sha256,
            ),
            source=source,
            generation=generation,
        )

    def test_validated_generation_can_be_published_and_read(
        self, case: GenerationCase
    ) -> None:
        assert (
            case.repository.validate(case.source, case.generation.name, verify=True)
            is not None
        )
        store.publish_generation(
            case.generation.parent, case.generation, "data/raw/source.zip"
        )
        assert case.repository.existing(case.source) == case.repository.validate(
            case.source, case.generation.name
        )

    def test_corrupt_member_and_local_replacement_are_rejected(
        self, case: GenerationCase
    ) -> None:
        store.publish_generation(
            case.generation.parent, case.generation, "data/raw/source.zip"
        )
        case.source.parent.mkdir(parents=True)
        case.source.write_bytes(b"replacement")
        assert case.repository.existing(case.source) is None
        member = case.generation / "member_000.parquet"
        member.write_bytes(b"corrupt")
        assert (
            case.repository.validate(case.source, case.generation.name, verify=True)
            is None
        )

    def test_malformed_pointer_falls_back_to_cache_miss(
        self, case: GenerationCase
    ) -> None:
        store.write_json(
            case.generation.parent / "current.json",
            {"generation": 42, "source_path": "data/raw/source.zip"},
        )
        assert case.repository.existing(case.source) is None

    def test_malformed_member_metadata_rejects_generation(
        self, case: GenerationCase
    ) -> None:
        path = case.generation / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["members"][0]["bytes"] = str(manifest["members"][0]["bytes"])
        store.write_json(path, manifest)
        assert case.repository.validate(case.source, case.generation.name) is None

    def test_extra_manifest_fields_remain_in_legacy_result(
        self, case: GenerationCase
    ) -> None:
        path = case.generation / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["legacy_extra"] = {"retained": True}
        store.write_json(path, manifest)
        validated = case.repository.validate(case.source, case.generation.name)
        assert validated is not None
        assert validated[1] == manifest
