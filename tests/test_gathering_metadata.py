"""Policy and operational metadata retain strict budgets and safe recovery."""

import json
from pathlib import Path

import pytest

from airline_research.gathering import cache, storage, store


class TestGatheringMetadata:
    @pytest.fixture
    def cache_root(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        monkeypatch.setattr(cache, "ROOT", tmp_path)
        monkeypatch.setattr(cache, "RAW_ROOT", tmp_path / "data/raw")
        monkeypatch.setattr(cache, "CACHE_ROOT", tmp_path / "data/parquet")
        cache.CACHE_ROOT.mkdir(parents=True)
        return cache.CACHE_ROOT

    def test_policy_defaults_and_preserves_extra_fields(self, cache_root: Path) -> None:
        assert storage.view_budget() == cache.VIEW_BUDGET
        store.write_json(
            cache_root / "policy.json",
            {"version": 1, "view_budget_bytes": 17, "legacy_extra": "retained"},
        )
        assert storage.view_budget() == 17

    @pytest.mark.parametrize(
        "version",
        [pytest.param(1.0, id="float"), pytest.param(True, id="boolean")],
    )
    def test_policy_keeps_legacy_equal_versions(
        self, cache_root: Path, version: float | bool
    ) -> None:
        store.write_json(
            cache_root / "policy.json",
            {"version": version, "view_budget_bytes": 17},
        )
        assert storage.view_budget() == 17

    @pytest.mark.parametrize(
        "policy",
        [
            pytest.param({"version": 2, "view_budget_bytes": 17}, id="version"),
            pytest.param({"version": 1, "view_budget_bytes": -1}, id="negative"),
            pytest.param({"version": 1, "view_budget_bytes": True}, id="boolean"),
            pytest.param({"version": 1, "view_budget_bytes": "17"}, id="string"),
        ],
    )
    def test_invalid_policy_keeps_error_message(
        self, cache_root: Path, policy: dict[str, object]
    ) -> None:
        store.write_json(cache_root / "policy.json", policy)
        with pytest.raises(ValueError, match="Invalid reader-view policy; repair"):
            storage.view_budget()

    def test_missing_policy_budget_keeps_key_error(self, cache_root: Path) -> None:
        store.write_json(cache_root / "policy.json", {"version": 1})
        with pytest.raises(KeyError, match="view_budget_bytes"):
            storage.view_budget()

    def test_operation_write_preserves_healthy_records(self, cache_root: Path) -> None:
        path = cache_root / "operations.json"
        store.write_json(
            path,
            {
                "view": {
                    "max_temporary_peak_bytes": 30,
                    "legacy_extra": "retained",
                },
                "corrupt": {"max_temporary_peak_bytes": "bad"},
            },
        )
        storage.record_operation("view", 20, 8)
        records = json.loads(path.read_text())
        assert records["view"]["max_temporary_peak_bytes"] == 30
        assert records["view"]["last_preflight_additional_bytes"] == 8
        assert "corrupt" not in records

    def test_corrupt_operations_report_as_empty(self, cache_root: Path) -> None:
        (cache_root / "operations.json").write_text("{")
        assert storage.report()["observed_builds"] == {}
