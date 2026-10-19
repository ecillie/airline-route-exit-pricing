"""Injected retention keeps source generations and records bounded view work."""

from dataclasses import dataclass
from pathlib import Path

import pytest

from airline_research.gathering import store


@dataclass(slots=True, kw_only=True, frozen=True)
class RetentionCase:
    repository: store.RetentionStore
    generation: Path
    view: Path


class TestRetentionStore:
    @pytest.fixture
    def case(self, tmp_path: Path) -> RetentionCase:
        root = tmp_path / "project"
        cache_root = root / "cache"
        logical = root / "data/raw/sample.zip"
        folder = cache_root / "data/raw/sample"
        generation = folder / ("generation_" + "a" * 32)
        view = generation / ("view_" + "b" * 24)
        view.mkdir(parents=True)
        store.write_json(view / "manifest.json", {"parts": []})
        (view / "part_00000.parquet").write_bytes(b"part")

        def managed(path: Path) -> bool:
            return path == logical

        def resolve_bundle(path: Path) -> Path:
            assert path == logical
            return folder

        def clock_ns() -> int:
            return 42

        return RetentionCase(
            repository=store.RetentionStore(
                root=root,
                cache_root=cache_root,
                view_budget_default=33,
                managed=managed,
                resolve_bundle=resolve_bundle,
                clock_ns=clock_ns,
            ),
            generation=generation,
            view=view,
        )

    def test_dry_run_and_eviction_keep_generation(self, case: RetentionCase) -> None:
        assert case.repository.view_budget() == 33
        assert list(case.repository.views()) == [case.view]
        removed: list[dict[str, str | int]] = []
        assert case.repository.trim_views(0, dry_run=True, removed=removed) == 0
        assert case.view.exists()
        assert removed[0]["bytes"] == store.tree_bytes(case.view)
        assert case.repository.trim_views(0) == 0
        assert not case.view.exists()
        assert case.generation.is_dir()

    def test_operation_record_uses_injected_clock(self, case: RetentionCase) -> None:
        case.repository.record_operation("view", 19, 23)
        records = store.read_operation_records(
            case.repository.cache_root / "operations.json"
        )
        assert records["view"]["last_finished_ns"] == 42
        assert records["view"]["max_temporary_peak_bytes"] == 19
        assert records["view"]["last_preflight_additional_bytes"] == 23
