"""Injected gathering leases retain nested ownership and summary depth."""

import os
import threading
from pathlib import Path

import pytest

from airline_research.gathering import cache
from airline_research.gathering.policy import CapacityPolicy
from airline_research.gathering.services import DownloadCapacityGuard, LeaseLifecycle


class TestLeaseLifecycle:
    @pytest.fixture
    def lifecycle(self, tmp_path: Path) -> LeaseLifecycle:
        return LeaseLifecycle(
            state=threading.local(),
            cache_root=tmp_path / "cache",
            lock_factory=cache._lock,
            process_id=os.getpid,
        )

    def test_nested_reader_and_exclusive_guard(self, lifecycle: LeaseLifecycle) -> None:
        with lifecycle.lease():
            record = lifecycle.active_record()
            assert record is not None
            assert record["count"] == 1
            with lifecycle.lease():
                assert lifecycle.active_record() is record
                assert record["count"] == 2
                with pytest.raises(RuntimeError, match="active reader"):
                    with lifecycle.lease(exclusive=True):
                        pass
            assert record["count"] == 1
        assert lifecycle.active_record() is None
        assert record["count"] == 0

    def test_out_of_order_closure_keeps_shared_record(
        self, lifecycle: LeaseLifecycle
    ) -> None:
        first = lifecycle.lease()
        second = lifecycle.lease()
        first.__enter__()
        second.__enter__()
        record = lifecycle.active_record()
        assert record is not None
        first.__exit__(None, None, None)
        assert lifecycle.active_record() is record
        assert record["count"] == 1
        second.__exit__(None, None, None)
        assert lifecycle.active_record() is None
        assert record["count"] == 0

    def test_summary_depth_restores_after_nested_exit(
        self, lifecycle: LeaseLifecycle
    ) -> None:
        assert lifecycle.summary_depth() == 0
        with lifecycle.summary_build():
            assert lifecycle.summary_depth() == 1
            with lifecycle.summary_build():
                assert lifecycle.summary_depth() == 2
            assert lifecycle.summary_depth() == 1
        assert lifecycle.summary_depth() == 0


class TestDownloadCapacityGuard:
    @pytest.fixture
    def guard(self, tmp_path: Path) -> DownloadCapacityGuard:
        cache_root = tmp_path.joinpath("external-project", "data", "parquet")
        lifecycle = LeaseLifecycle(
            state=threading.local(),
            cache_root=cache_root,
            lock_factory=cache._lock,
            process_id=os.getpid,
        )

        def free_bytes(_path: Path) -> int:
            return 110

        return DownloadCapacityGuard(
            lifecycle=lifecycle,
            capacity=CapacityPolicy(reserve_bytes=100, free_bytes=free_bytes),
        )

    def test_only_active_cache_downloads_use_injected_capacity(
        self, guard: DownloadCapacityGuard, tmp_path: Path
    ) -> None:
        destination = guard.lifecycle.cache_root.joinpath(".download_test", "part.zip")
        guard(destination, 11)

        with guard.lifecycle.lease():
            guard(tmp_path.joinpath("outside.zip"), 11)
            guard(destination, 10)
            with pytest.raises(OSError, match="5 GiB free space"):
                guard(destination, 11)

    @pytest.fixture
    def legacy_destination(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> Path:
        cache_root = tmp_path.joinpath("legacy", "data", "parquet")
        monkeypatch.setattr(cache, "CACHE_ROOT", cache_root)
        monkeypatch.setattr(cache, "RESERVE", 100)

        def free_bytes(_path: Path) -> int:
            return 110

        monkeypatch.setattr(cache, "_disk_free", free_bytes)
        return cache_root.joinpath(".download_test", "part.zip")

    def test_default_guard_uses_current_cache_root(
        self, legacy_destination: Path
    ) -> None:
        cache.guard_download(legacy_destination, 11)
        with cache._lease():
            cache.guard_download(legacy_destination, 10)
            with pytest.raises(OSError, match="5 GiB free space"):
                cache.guard_download(legacy_destination, 11)
