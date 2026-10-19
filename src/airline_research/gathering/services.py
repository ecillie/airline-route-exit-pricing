"""Own gathering leases and summary depth through injected process resources."""

import contextlib
import json
import threading
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast, runtime_checkable

from .domain import GatheringPaths
from .policy import CapacityPolicy, ManagedSourcePolicy
from .schemas import LeaseRecord


@runtime_checkable
class LockFactory(Protocol):
    def __call__(
        self,
        path: Path,
        *,
        shared: bool = False,
        blocking: bool = True,
    ) -> AbstractContextManager[object]: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class LeaseLifecycle:
    state: threading.local
    cache_root: Path
    lock_factory: LockFactory
    process_id: Callable[[], int]

    def current_record(self) -> LeaseRecord | None:
        return cast(LeaseRecord | None, getattr(self.state, "value", None))

    def active_record(self) -> LeaseRecord | None:
        record = self.current_record()
        if record is None or record["count"] <= 0 or record["pid"] != self.process_id():
            return None
        return record

    def summary_depth(self) -> int:
        return cast(int, getattr(self.state, "summary_depth", 0))

    @contextlib.contextmanager
    def summary_build(self) -> Generator[None, None, None]:
        previous = self.summary_depth()
        self.state.summary_depth = previous + 1
        try:
            yield
        finally:
            self.state.summary_depth = previous

    def acquire_record(self, *, exclusive: bool = False) -> LeaseRecord:
        record = self.active_record()
        if record is not None:
            if exclusive:
                raise RuntimeError("Maintenance cannot run inside an active reader")
            record["count"] += 1
            return record
        if self.cache_root.is_symlink():
            raise ValueError("Storage symlinks are not supported")
        self.cache_root.mkdir(parents=True, exist_ok=True)
        lock = self.lock_factory(
            self.cache_root.joinpath(".maintenance.lock"), shared=not exclusive
        )
        lock.__enter__()
        record = LeaseRecord(count=1, lock=lock, pid=self.process_id())
        self.state.value = record
        return record

    def release_record(self, record: LeaseRecord) -> None:
        record["count"] -= 1
        if record["count"] == 0:
            record["lock"].__exit__(None, None, None)

    @contextlib.contextmanager
    def lease(self, *, exclusive: bool = False) -> Generator[None, None, None]:
        record = self.acquire_record(exclusive=exclusive)
        try:
            yield
        finally:
            self.release_record(record)


@dataclass(slots=True, kw_only=True, frozen=True)
class DownloadCapacityGuard:
    lifecycle: LeaseLifecycle
    capacity: CapacityPolicy

    def __call__(self, destination: Path, additional: int) -> None:
        path = Path(destination).resolve()
        if self.lifecycle.active_record() is None:
            return
        if not path.is_relative_to(self.lifecycle.cache_root.resolve()):
            return
        if violation := self.capacity.find_violation(path.parent, additional):
            raise violation


@dataclass(slots=True, kw_only=True, frozen=True)
class SourceCatalog:
    root: Path
    cache_root: Path
    read_inventory: Callable[[], str]

    def registered(self, directory: Path) -> list[Path]:
        directory = Path(directory).resolve()
        data_root = (self.root / "data").resolve()
        if not directory.is_relative_to(data_root) and not data_root.is_relative_to(
            directory
        ):
            return []
        rows = json.loads(self.read_inventory())
        paths = [self.root / row["path"] for row in rows]
        if self.cache_root.exists():
            for marker in self.cache_root.rglob("current.json"):
                try:
                    path = self.root / json.loads(marker.read_text())["source_path"]
                    paths.append(path)
                except (OSError, ValueError, KeyError):
                    continue
        return sorted(
            {p.resolve() for p in paths if p.resolve().is_relative_to(directory)}
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class SourcePathService:
    paths: GatheringPaths
    read_inventory: Callable[[], str]

    def managed(self, path: Path) -> bool:
        return ManagedSourcePolicy(paths=self.paths).accepts(path)

    def registered(self, directory: Path) -> list[Path]:
        return SourceCatalog(
            root=self.paths.root,
            cache_root=self.paths.cache_root,
            read_inventory=self.read_inventory,
        ).registered(directory)

    def bundle(self, path: Path) -> Path:
        source = path.resolve()
        if not self.managed(source):
            raise ValueError(f"Not a registered repository source location: {source}")
        folder = self.paths.cache_root.joinpath(
            source.relative_to(self.paths.root).with_suffix("")
        )
        for parent in (folder, *folder.parents):
            if parent.is_symlink():
                raise ValueError("Storage symlinks are not supported")
            if parent == self.paths.cache_root:
                break
        return folder
