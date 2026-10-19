"""Filesystem operations shared by gathering cache, retention, and summaries."""

import contextlib
import json
import os
import re
import shutil
import uuid
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import pyarrow.parquet as pq

from .schemas import (
    OperationRecord,
    SourceManifest,
    SourceMember,
    parse_current_pointer,
    parse_operation_records,
    parse_reader_view_policy,
    parse_source_manifest,
)

VIEW_NAME = re.compile(r"(?:view_[0-9a-f]{24}|retired_view_[0-9a-f]{32})\Z")
GENERATION_NAME = re.compile(r"generation_[0-9a-f]{32}\Z")


def sync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_json(path: Path, value: object) -> None:
    with path.open("w") as stream:
        stream.write(json.dumps(value, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


@contextlib.contextmanager
def file_lock(
    path: Path, *, shared: bool = False, blocking: bool = True
) -> Generator[BinaryIO, None, None]:
    import fcntl

    with path.open("a+b") as stream:
        operation = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
        fcntl.flock(stream, operation | (0 if blocking else fcntl.LOCK_NB))
        try:
            yield stream
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def local_file(directory: Path, name: str) -> Path:
    if not isinstance(name, str) or Path(name).name != name or name in ("", ".", ".."):
        raise ValueError("Invalid storage member name")
    path = directory / name
    if path.is_symlink() or directory.is_symlink():
        raise ValueError("Storage symlinks are not supported")
    if path.resolve().parent != directory.resolve():
        raise ValueError("Storage member escapes its directory")
    return path


def files_under(path: Path) -> Generator[Path, None, None]:
    path = Path(path)
    if path.is_symlink() or not path.exists():
        return
    for directory, names, files in os.walk(path, followlinks=False):
        names[:] = sorted(n for n in names if not (Path(directory) / n).is_symlink())
        for name in sorted(files):
            file = Path(directory) / name
            if not file.is_symlink():
                yield file


def tree_bytes(path: Path) -> int:
    return sum(file.stat().st_size for file in files_under(path))


def removable_view(path: Path) -> bool:
    return all(
        not part.is_symlink()
        and part.is_file()
        and (
            part.name == "manifest.json"
            or re.fullmatch(r"part_\d+\.parquet", part.name)
        )
        for part in path.iterdir()
    )


def read_operation_records(path: Path) -> dict[str, OperationRecord]:
    if not path.exists():
        return {}
    try:
        return parse_operation_records(json.loads(path.read_text()))
    except (OSError, ValueError):
        return {}


def publish_generation(folder: Path, generation: Path, identity: str) -> None:
    pointer = folder / (".current_" + uuid.uuid4().hex + ".json")
    write_json(pointer, {"generation": generation.name, "source_path": identity})
    pointer.replace(folder / "current.json")
    sync_directory(folder)


@dataclass(slots=True, kw_only=True, frozen=True)
class GenerationStore:
    root: Path
    version: int
    resolve_bundle: Callable[[Path], Path]
    sha256: Callable[[Path], str]

    def validate(
        self, path: Path, name: str, *, verify: bool = False
    ) -> tuple[Path, SourceManifest] | None:
        try:
            if not isinstance(name, str) or not name.startswith("generation_"):
                return None
            generation = local_file(self.resolve_bundle(path), name)
            manifest = parse_source_manifest(
                json.loads(local_file(generation, "manifest.json").read_text())
            )
            identity = str(Path(path).resolve().relative_to(self.root))
            if (
                manifest["version"] != self.version
                or manifest["source_path"] != identity
                or manifest["source_verified"] is not True
                or not manifest["members"]
            ):
                return None
            files: set[str] = set()

            def valid_member(member: SourceMember) -> bool:
                file = local_file(generation, member["file"])
                if file.suffix != ".parquet" or file.name in files:
                    return False
                files.add(file.name)
                stat = file.stat()
                if stat.st_size != member["bytes"]:
                    return False
                if (verify or stat.st_mtime_ns != member["mtime_ns"]) and self.sha256(
                    file
                ) != member["sha256"]:
                    return False
                if verify:
                    with pq.ParquetFile(file) as parquet:
                        if (
                            parquet.metadata.num_rows != member["rows"]
                            or parquet.schema_arrow.names != member["columns"]
                        ):
                            return False
                return True

            if not all(valid_member(member) for member in manifest["members"]):
                return None
            return generation, manifest
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def existing(self, path: Path) -> tuple[Path, SourceManifest] | None:
        try:
            pointer = parse_current_pointer(
                json.loads((self.resolve_bundle(path) / "current.json").read_text())
            )
            if pointer["source_path"] != str(
                Path(path).resolve().relative_to(self.root)
            ):
                return None
            existing = self.validate(path, pointer["generation"])
            if existing is None:
                return None
            generation, manifest = existing
            if Path(path).is_file():
                if self.sha256(path) != (
                    manifest.get("logical_source_sha256") or manifest["source_sha256"]
                ):
                    return None
            return generation, manifest
        except (OSError, ValueError, KeyError, TypeError):
            return None


@dataclass(slots=True, kw_only=True, frozen=True)
class RetentionStore:
    root: Path
    cache_root: Path
    view_budget_default: int
    managed: Callable[[Path], bool]
    resolve_bundle: Callable[[Path], Path]
    clock_ns: Callable[[], int]

    def view_budget(self) -> int:
        path = local_file(self.cache_root, "policy.json")
        if not path.exists():
            return self.view_budget_default
        policy = json.loads(path.read_text())
        policy["view_budget_bytes"]
        try:
            return parse_reader_view_policy(policy)
        except ValueError as exc:
            raise ValueError(
                "Invalid reader-view policy; repair policy.json before building a view"
            ) from exc

    def bundles(self) -> Generator[tuple[Path, Path, list[Path]], None, None]:
        root = self.cache_root / "data"
        if root.is_symlink():
            raise ValueError("Storage symlinks are not supported")
        if not root.exists():
            return
        for directory, names, files in os.walk(root, followlinks=False):
            folder = Path(directory)
            names[:] = sorted(n for n in names if not (folder / n).is_symlink())
            generations = [folder / n for n in names if GENERATION_NAME.fullmatch(n)]
            if (
                generations
                or "current.json" in files
                or ".source.lock" in files
                or any(n.startswith((".build_", ".download_")) for n in names)
            ):
                logical = self.root / (
                    str(folder.relative_to(self.cache_root)) + ".zip"
                )
                if self.managed(logical) and self.resolve_bundle(logical) == folder:
                    yield logical, folder, generations
                    names[:] = []

    def views(self) -> Generator[Path, None, None]:
        for _, _, generations in self.bundles():
            for generation in generations:
                for path in generation.iterdir():
                    if (
                        VIEW_NAME.fullmatch(path.name)
                        and path.is_dir()
                        and not path.is_symlink()
                    ):
                        yield path

    def trim_views(
        self,
        target: int,
        *,
        dry_run: bool = False,
        removed: list[dict[str, str | int]] | None = None,
        preserve_summaries: bool = False,
    ) -> int:
        entries: list[tuple[bool, int, str, Path, int]] = []
        for path in self.views():
            try:
                spec = json.loads(local_file(path, "manifest.json").read_text())
                summary = isinstance(spec, dict) and isinstance(
                    spec.get("summary_identity"), dict
                )
            except (OSError, ValueError, TypeError):
                summary = False
            entries.append(
                (summary, path.stat().st_mtime_ns, str(path), path, tree_bytes(path))
            )
        entries.sort()
        total = sum(size for _, _, _, _, size in entries)
        for summary, _, _, path, size in entries:
            if total <= target:
                break
            if summary and preserve_summaries:
                continue
            if not removable_view(path):
                continue
            key = path.name.removeprefix("view_")
            lock = path.parent / (".view_" + key + ".lock")
            try:
                with file_lock(lock, blocking=False):
                    if not dry_run:
                        shutil.rmtree(path)
                    total -= size
                    if removed is not None:
                        removed.append(
                            {
                                "path": str(path.relative_to(self.cache_root)),
                                "bytes": size,
                            }
                        )
            except BlockingIOError:
                continue
        return total

    def record_operation(
        self, kind: str, peak_bytes: int, reservation_bytes: int
    ) -> None:
        path = local_file(self.cache_root, "operations.json")
        records = read_operation_records(path)
        previous = records.get(kind, {})
        records[kind] = {
            "last_finished_ns": self.clock_ns(),
            "last_temporary_peak_bytes": peak_bytes,
            "max_temporary_peak_bytes": max(
                peak_bytes, previous.get("max_temporary_peak_bytes", 0)
            ),
            "last_preflight_additional_bytes": reservation_bytes,
        }
        work = local_file(self.cache_root, ".operations.json")
        write_json(work, records)
        work.replace(path)
        sync_directory(self.cache_root)
