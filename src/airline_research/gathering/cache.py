"""Lossless source records in Parquet, with exact pandas reader projections.

Source fields retain their original text, including leading zeros and decimal
spellings. Typed views use the original pandas CSV parser once per projection
and batch size. Subsequent reads use typed Parquet without CSV parsing. This
preserves both whole-file inference and the original chunk-dependent arithmetic.
"""

import contextlib
import functools
import hashlib
import importlib.resources
import json
import os
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from collections.abc import Callable, Collection, Generator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, BinaryIO, cast

import pandas as pd
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq
from pydantic import __version__ as pydantic_version

from ..util.paths import default_project_root, is_checkout_package
from . import schemas, store
from .domain import GatheringPaths
from .policy import CapacityPolicy
from .schemas import SourceMember, parse_view_manifest
from .services import (
    DownloadCapacityGuard,
    LeaseLifecycle,
    SourcePathService,
)
from .store import file_lock as _lock
from .store import local_file as _local_file
from .store import sync_directory as _sync_directory
from .store import write_json as _json

ROOT = Path(__file__).absolute().parents[3]
RAW_ROOT = ROOT / "data/raw"
CACHE_ROOT = ROOT / "data/parquet"
VERSION = 1
RESERVE: int = 5 * 1024**3
VIEW_BUDGET = 256 * 1024**2
_LEASE_STATE = threading.local()


@functools.cache
def _reader_code_sha256() -> str:
    sources = (
        ("cache.py", Path(__file__).read_bytes()),
        ("schemas.py", Path(schemas.__file__).read_bytes()),
        ("store.py", Path(store.__file__).read_bytes()),
    )
    return hashlib.sha256(
        b"".join(name.encode() + b"\0" + content for name, content in sources)
    ).hexdigest()


def lease_lifecycle() -> LeaseLifecycle:
    return LeaseLifecycle(
        state=_LEASE_STATE,
        cache_root=default_gathering_paths().cache_root,
        lock_factory=_lock,
        process_id=os.getpid,
    )


@contextlib.contextmanager
def _summary_build() -> Generator[None]:
    with lease_lifecycle().summary_build():
        yield


def sha256(path: str | Path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while block := stream.read(1024**2):
            digest.update(block)
    return digest.hexdigest()


def _publish(folder: Path, generation: Path, identity: str):
    store.publish_generation(folder, generation, identity)


def _disk_free(path: Path) -> int:
    return shutil.disk_usage(path).free


def _headroom(path: Path, additional: int = 0) -> None:
    policy = CapacityPolicy(reserve_bytes=RESERVE, free_bytes=_disk_free)
    if violation := policy.find_violation(Path(path), additional):
        raise violation


def guard_download(destination: str | Path, additional: int):
    DownloadCapacityGuard(
        lifecycle=lease_lifecycle(),
        capacity=CapacityPolicy(reserve_bytes=RESERVE, free_bytes=_disk_free),
    )(Path(destination), additional)


@contextlib.contextmanager
def _lease(*, exclusive: bool = False) -> Generator[None]:
    with lease_lifecycle().lease(exclusive=exclusive):
        yield


def default_gathering_paths() -> GatheringPaths:
    if is_checkout_package():
        return GatheringPaths(root=ROOT, raw_root=RAW_ROOT, cache_root=CACHE_ROOT)
    root = default_project_root()
    return GatheringPaths(
        root=root,
        raw_root=root.joinpath("data", "raw"),
        cache_root=root.joinpath("data", "parquet"),
    )


def legacy_source_paths() -> SourcePathService:
    return SourcePathService(paths=default_gathering_paths(), read_inventory=_read_source_inventory)


def managed(path: str | Path):
    return legacy_source_paths().managed(Path(path))


def _read_source_inventory() -> str:
    package_name = __name__.rpartition(".")[0]
    return importlib.resources.files(package_name).joinpath("sources.json").read_text()


def registered(directory: str | Path):
    return legacy_source_paths().registered(Path(directory))


def bundle(path: str | Path):
    return legacy_source_paths().bundle(Path(path))


def generation_store() -> store.GenerationStore:
    return generation_store_with_paths(legacy_source_paths())


def generation_store_with_paths(paths: SourcePathService) -> store.GenerationStore:
    return store.GenerationStore(
        root=paths.paths.root,
        version=VERSION,
        resolve_bundle=paths.bundle,
        sha256=sha256,
    )


def retention_store() -> store.RetentionStore:
    return retention_store_with_paths(legacy_source_paths())


def retention_store_with_paths(paths: SourcePathService) -> store.RetentionStore:
    return store.RetentionStore(
        root=paths.paths.root,
        cache_root=paths.paths.cache_root,
        view_budget_default=VIEW_BUDGET,
        managed=paths.managed,
        resolve_bundle=paths.bundle,
        clock_ns=time.time_ns,
    )


def _generation(path: Path, name: str, *, verify: bool = False):
    return generation_store().validate(path, name, verify=verify)


def _existing(path: Path):
    return generation_store().existing(path)


def cached(path: Path):
    return managed(path) and _existing(path) is not None


def _csv_reader(stream: IO[bytes], columns: list[str]):
    return pacsv.open_csv(
        stream,
        read_options=pacsv.ReadOptions(column_names=columns, skip_rows=1, block_size=8 * 1024**2),
        parse_options=pacsv.ParseOptions(newlines_in_values=True),
        convert_options=pacsv.ConvertOptions(
            column_types={c: pa.string() for c in columns},
            strings_can_be_null=False,
            null_values=[],
        ),
    )


@dataclass(slots=True, frozen=True)
class SourceBuildServices:
    paths: SourcePathService
    lifecycle: LeaseLifecycle
    generations: store.GenerationStore
    retention: store.RetentionStore
    check_headroom: Callable[[Path, int], None]
    publish: Callable[[Path, Path, str], None]
    clock_ns: Callable[[], int]
    generation_name: Callable[[], str]
    fetch_raw: Callable[[Path, Path], None]


def new_generation_name() -> str:
    return "generation_" + uuid.uuid4().hex


def legacy_source_build_services() -> SourceBuildServices:
    paths = legacy_source_paths()
    return SourceBuildServices(
        paths=paths,
        lifecycle=lease_lifecycle(),
        generations=generation_store_with_paths(paths),
        retention=retention_store_with_paths(paths),
        check_headroom=_headroom,
        publish=_publish,
        clock_ns=time.time_ns,
        generation_name=new_generation_name,
        fetch_raw=_fetch,
    )


def convert(source: Path, logical_path: Path | None = None):
    return convert_with_services(legacy_source_build_services(), source, logical_path)


def convert_with_services(
    services: SourceBuildServices, source: Path, logical_path: Path | None = None
):
    logical_path = Path(logical_path if logical_path is not None else source).resolve()
    folder = services.paths.bundle(logical_path)
    folder.mkdir(parents=True, exist_ok=True)
    with (
        services.lifecycle.lease(),
        services.lifecycle.lock_factory(folder / ".source.lock"),
        services.lifecycle.lock_factory(services.paths.paths.build_lock),
    ):
        return _convert_source_unlocked(services, source, logical_path)


def _convert_unlocked(source: Path, logical_path: Path):
    return _convert_source_unlocked(legacy_source_build_services(), source, logical_path)


def _convert_source_unlocked(services: SourceBuildServices, source: Path, logical_path: Path):
    source = Path(source)
    logical_path = Path(logical_path if logical_path is not None else source).resolve()
    folder = services.paths.bundle(logical_path)
    folder.mkdir(parents=True, exist_ok=True)
    services.check_headroom(folder, 0)
    generation_name = services.generation_name()
    destination = folder / generation_name
    source_stat = source.stat()
    manifest = {
        "version": services.generations.version,
        "source_path": services.paths.paths.source_identity(logical_path),
        "source_bytes": source_stat.st_size,
        "source_mtime_ns": source_stat.st_mtime_ns,
        "source_sha256": services.generations.sha256(source),
        "field_encoding": "original CSV field text, no NA coercion",
        "logical_source_sha256": services.generations.sha256(logical_path)
        if logical_path.is_file()
        else None,
        "source_verified": True,
        "created_ns": services.clock_ns(),
        "members": [],
    }
    with tempfile.TemporaryDirectory(prefix=".build_", dir=folder) as temporary:
        work = Path(temporary)
        with zipfile.ZipFile(source) as archive:
            members = [
                m
                for m in archive.namelist()
                if m.lower().endswith((".csv", ".txt")) and not m.startswith("__MACOSX/")
            ]
            if not members:
                raise ValueError(f"No CSV/TXT member found in {source}")
            reservation = 2 * sum(archive.getinfo(m).file_size for m in members) + 1024**2 * len(
                members
            )
            services.check_headroom(folder, reservation)
            for number, name in enumerate(members):
                with archive.open(name) as stream:
                    columns = list(pd.read_csv(stream, nrows=0).columns)
                file = work / f"member_{number:03d}.parquet"
                rows, groups = 0, 0
                with archive.open(name) as stream:
                    reader = _csv_reader(stream, columns)
                    with pq.ParquetWriter(file, reader.schema, compression="zstd") as writer:
                        for batch in reader:
                            writer.write_batch(batch, row_group_size=batch.num_rows)
                            rows += batch.num_rows
                            groups += 1
                            services.check_headroom(folder, 0)
                parquet = pq.ParquetFile(file)
                with archive.open(name) as stream:
                    verified_groups = 0
                    for i, batch in enumerate(_csv_reader(stream, columns)):
                        if not parquet.read_row_group(i).equals(pa.Table.from_batches([batch])):
                            raise AssertionError(
                                f"Source/Parquet mismatch in {source.name}, {name}, batch {i}"
                            )
                        verified_groups += 1
                if verified_groups != groups or parquet.metadata.num_rows != rows:
                    raise AssertionError("Source row coverage differs")
                parquet.close()
                manifest["members"].append(
                    {
                        "member": name,
                        "file": file.name,
                        "columns": columns,
                        "rows": rows,
                        "row_groups": groups,
                        "bytes": file.stat().st_size,
                        "mtime_ns": file.stat().st_mtime_ns,
                        "sha256": services.generations.sha256(file),
                    }
                )
        if services.generations.sha256(source) != manifest["source_sha256"]:
            raise RuntimeError(
                "Source archive changed during conversion; no generation was published"
            )
        _json(work / "manifest.json", manifest)
        download_bytes = source.stat().st_size if source.parent.name.startswith(".download_") else 0
        services.retention.record_operation(
            "source",
            store.tree_bytes(work) + download_bytes,
            reservation + download_bytes,
        )
        for file in work.glob("*.parquet"):
            with file.open("rb") as stream:
                os.fsync(stream.fileno())
        _sync_directory(work)
        work.rename(destination)
        _sync_directory(folder)
        services.publish(folder, destination, manifest["source_path"])
    return destination, manifest


def _fetch(logical_path: Path, destination: Path) -> None:
    from .acquisition_adapter import acquire_default_raw_source

    acquire_default_raw_source(logical_path, destination)


@dataclass(slots=True, frozen=True)
class RawSourceFetch:
    logical_path: Path
    fetch_raw: Callable[[Path, Path], None] = _fetch

    def __call__(self, destination: Path) -> None:
        self.fetch_raw(self.logical_path, destination)


def ensure(path: str | Path, *, force: bool = False, fetch: Callable[[Path], object] | None = None):
    return ensure_with_services(legacy_source_build_services(), path, force=force, fetch=fetch)


def ensure_with_services(
    services: SourceBuildServices,
    path: str | Path,
    *,
    force: bool = False,
    fetch: Callable[[Path], object] | None = None,
):
    path = Path(path).resolve()
    with services.lifecycle.lease():
        if not force and (existing := services.generations.existing(path)) is not None:
            return existing
        folder = services.paths.bundle(path)
        folder.mkdir(parents=True, exist_ok=True)
        with services.lifecycle.lock_factory(folder / ".source.lock"):
            if not force and (existing := services.generations.existing(path)) is not None:
                return existing
            with services.lifecycle.lock_factory(services.paths.paths.build_lock):
                return _ensure_source_unlocked(services, path, force=force, fetch=fetch)


def _ensure_unlocked(
    path: Path, *, force: bool = False, fetch: Callable[[Path], object] | None = None
):
    return _ensure_source_unlocked(legacy_source_build_services(), path, force=force, fetch=fetch)


def _ensure_source_unlocked(
    services: SourceBuildServices,
    path: Path,
    *,
    force: bool = False,
    fetch: Callable[[Path], object] | None = None,
):
    path = Path(path).resolve()
    existing = None if force else services.generations.existing(path)
    if existing is not None:
        return existing
    if path.is_file() and not force:
        return _convert_source_unlocked(services, path, path)
    folder = services.paths.bundle(path)
    folder.mkdir(parents=True, exist_ok=True)
    services.check_headroom(folder, 0)
    hint = 0
    try:
        pointer = json.loads((folder / "current.json").read_text())
        old = services.generations.validate(path, pointer["generation"])
        hint = old[1]["source_bytes"] if old else 0
    except (OSError, ValueError, KeyError, TypeError):
        pass
    services.check_headroom(folder, hint)
    with tempfile.TemporaryDirectory(prefix=".download_", dir=folder) as temporary:
        destination = Path(temporary) / path.name
        acquire = (
            fetch
            if fetch is not None
            else RawSourceFetch(logical_path=path, fetch_raw=services.fetch_raw)
        )
        acquire(destination)
        if not destination.is_file():
            raise RuntimeError(f"Downloader did not create {destination.name}")
        return _convert_source_unlocked(services, destination, path)


def _reader_identity():
    import numpy as np

    return {
        "version": VERSION,
        "pandas": pd.__version__,
        "arrow": pa.__version__,
        "numpy": np.__version__,
        "pydantic": pydantic_version,
        "reader_code": _reader_code_sha256(),
    }


def _view_key(columns: list[str], chunksize: int | None, member: str):
    value = {
        **_reader_identity(),
        "columns": columns,
        "chunksize": chunksize,
        "member": member,
    }
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:24]


def _read_typed(path: Path, part: Mapping[str, Any]):
    frame = pd.read_parquet(path)
    for col, dtype in part["dtypes"].items():
        frame[col] = frame[col].astype(dtype)
        if dtype == "object":
            frame.loc[frame[col].isna(), col] = float("nan")
    return frame


def _typed_member(
    generation: Path, member: SourceMember, columns: list[str], chunksize: int | None
):
    yield from _typed_member_with_services(
        legacy_source_build_services(), generation, member, columns, chunksize
    )


def _typed_member_with_services(
    services: SourceBuildServices,
    generation: Path,
    member: SourceMember,
    columns: list[str],
    chunksize: int | None,
):
    key = _view_key(columns, chunksize, member["file"])
    view = generation / ("view_" + key)
    lock = generation / (".view_" + key + ".lock")
    with services.lifecycle.lock_factory(lock, shared=True):
        spec = _view_spec_with_hash(services.generations.sha256, view, key, member)
        if spec is not None:
            os.utime(view, None)
            for part in spec["parts"]:
                yield _read_typed(view / part["file"], part)
            return
    with contextlib.ExitStack() as lifetime:
        with services.lifecycle.lock_factory(services.paths.paths.build_lock):
            lock_stream = cast(
                BinaryIO,
                lifetime.enter_context(services.lifecycle.lock_factory(lock)),
            )
            spec = _view_spec_with_hash(services.generations.sha256, view, key, member)
            if spec is None:
                work = Path(
                    lifetime.enter_context(
                        tempfile.TemporaryDirectory(prefix=".view_", dir=generation)
                    )
                )
                spec = _build_view_with_services(
                    services, work, generation, member, columns, chunksize
                )
                if view.exists():
                    if view.is_symlink():
                        raise ValueError("Storage symlinks are not supported")
                    shutil.rmtree(view)
                retention = services.retention
                budget = retention.view_budget()
                size = store.tree_bytes(work)
                intermediate = bool(services.lifecycle.summary_depth())
                remaining = (
                    budget
                    if intermediate or size > budget
                    else retention.trim_views(budget - size, preserve_summaries=True)
                )
                if not intermediate and size <= budget and remaining + size <= budget:
                    work.rename(view)
                    _sync_directory(generation)
                else:
                    view = work
            else:
                os.utime(view, None)
            import fcntl

            fcntl.flock(
                lock_stream,
                fcntl.LOCK_SH if view.name.startswith("view_") else fcntl.LOCK_UN,
            )
        for part in spec["parts"]:
            yield _read_typed(view / part["file"], part)


def _view_spec(view: Path, key: str, member: Mapping[str, object]):
    return _view_spec_with_hash(sha256, view, key, member)


def _view_spec_with_hash(
    hash_file: Callable[[Path], str], view: Path, key: str, member: Mapping[str, object]
):
    try:
        if view.is_symlink():
            raise ValueError("Storage symlinks are not supported")
        spec = json.loads(_local_file(view, "manifest.json").read_text())
        digest = spec.pop("manifest_sha256")
        if hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest() != digest:
            return None
        spec = parse_view_manifest(spec)
        if (
            spec["view_key"] != key
            or spec["source_sha256"] != member["sha256"]
            or not spec["parts"]
            or sum(p["rows"] for p in spec["parts"]) != member["rows"]
        ):
            return None
        if not all(
            (file := _local_file(view, part["file"])).name == f"part_{index:05d}.parquet"
            and hash_file(file) == part["sha256"]
            for index, part in enumerate(spec["parts"])
        ):
            return None
        return spec
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _build_view(
    work: Path, generation: Path, member: SourceMember, columns: list[str], chunksize: int | None
):
    return _build_view_with_services(
        legacy_source_build_services(), work, generation, member, columns, chunksize
    )


def _build_view_with_services(
    services: SourceBuildServices,
    work: Path,
    generation: Path,
    member: SourceMember,
    columns: list[str],
    chunksize: Any,
):
    if services.generations.sha256(generation / member["file"]) != member["sha256"]:
        raise RuntimeError("Source Parquet checksum mismatch; gather again with --force")
    services.check_headroom(generation, 0)

    csv_path = work / "projection.csv"
    empty_projection = pa.table({column: pa.array([], type=pa.string()) for column in columns})
    with pa.BufferOutputStream() as header_buffer:
        pacsv.write_csv(empty_projection, header_buffer)
        header_bytes = header_buffer.getvalue().size
    batch_count = 0
    with pq.ParquetFile(generation / member["file"]) as parquet:
        with csv_path.open("wb") as stream:
            for batch in parquet.iter_batches(batch_size=65536, columns=columns):
                pacsv.write_csv(
                    batch,
                    stream,
                    write_options=pacsv.WriteOptions(include_header=batch_count == 0),
                )
                batch_count += 1
                services.check_headroom(work, 0)
            if batch_count == 0:
                pacsv.write_csv(empty_projection, stream)
    projection_bytes = (
        csv_path.stat().st_size + (batch_count - 1) * header_bytes if batch_count > 0 else 0
    )
    rows = member["rows"]
    parts = 1 if chunksize is None else max(1, (rows + chunksize - 1) // chunksize)
    estimated_bytes = projection_bytes * 3 + parts * (65536 + len(columns) * 4096)
    services.check_headroom(work, estimated_bytes)
    parsed = pd.read_csv(csv_path, low_memory=False, chunksize=chunksize)
    frames = [parsed] if chunksize is None else parsed
    spec = {
        "view_key": _view_key(columns, chunksize, member["file"]),
        "source_sha256": member["sha256"],
        "parts": [],
    }
    try:
        for i, frame in enumerate(frames):
            file = work / f"part_{i:05d}.parquet"
            frame.to_parquet(file, compression="zstd")
            part = {
                "file": file.name,
                "rows": len(frame),
                "dtypes": {c: str(d) for c, d in frame.dtypes.items()},
                "sha256": services.generations.sha256(file),
            }
            pd.testing.assert_frame_equal(frame, _read_typed(file, part), check_exact=True)
            spec["parts"].append(part)
            services.check_headroom(work, 0)
    finally:
        if chunksize is not None:
            parsed.close()
    peak_bytes = store.tree_bytes(work)
    csv_path.unlink()
    spec["manifest_sha256"] = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
    _json(work / "manifest.json", spec)
    services.retention.record_operation(
        "view",
        max(peak_bytes, store.tree_bytes(work)),
        estimated_bytes,
    )
    for file in work.glob("*.parquet"):
        with file.open("rb") as stream:
            os.fsync(stream.fileno())
    _sync_directory(work)
    return spec


def read_chunks(
    path: str | Path,
    *,
    wanted_columns: Collection[str] | None = None,
    chunksize: int | None = 250000,
    first_csv: bool = False,
    exact_columns: Collection[str] | None = None,
):
    yield from read_chunks_with_services(
        legacy_source_build_services(),
        path,
        wanted_columns=wanted_columns,
        chunksize=chunksize,
        first_csv=first_csv,
        exact_columns=exact_columns,
    )


def read_chunks_with_services(
    services: SourceBuildServices,
    path: str | Path,
    *,
    wanted_columns: Collection[str] | None = None,
    chunksize: int | None = 250000,
    first_csv: bool = False,
    exact_columns: Collection[str] | None = None,
) -> Generator[pd.DataFrame]:
    with services.lifecycle.lease():
        yield from _read_chunks_with_services(
            services,
            path,
            wanted_columns=wanted_columns,
            chunksize=chunksize,
            first_csv=first_csv,
            exact_columns=exact_columns,
        )


def _read_chunks(
    path: str | Path,
    *,
    wanted_columns: Collection[str] | None,
    chunksize: int | None,
    first_csv: bool,
    exact_columns: Collection[str] | None,
):
    yield from _read_chunks_with_services(
        legacy_source_build_services(),
        path,
        wanted_columns=wanted_columns,
        chunksize=chunksize,
        first_csv=first_csv,
        exact_columns=exact_columns,
    )


def _read_chunks_with_services(
    services: SourceBuildServices,
    path: str | Path,
    *,
    wanted_columns: Collection[str] | None,
    chunksize: int | None,
    first_csv: bool,
    exact_columns: Collection[str] | None,
) -> Generator[pd.DataFrame]:
    generation, manifest = ensure_with_services(services, path)
    members = manifest["members"]
    if first_csv:
        members = [m for m in members if m["member"].lower().endswith(".csv")][:1]
        if not members:
            raise ValueError(f"No CSV file found in ZIP archive: {Path(path).name}")
    from ..ingestion.common.bts import normalize_column_name

    for member in members:
        available = member["columns"]
        if exact_columns is not None:
            mapping = {c.strip(): c for c in available}
            missing = [c for c in exact_columns if c not in mapping]
            if missing:
                raise ValueError(
                    f"Missing columns in {Path(path).name}: {missing}\n"
                    f"Available columns: {list(mapping)}"
                )
            columns = [c for c in available if c.strip() in exact_columns]
        else:
            columns = [
                c
                for c in available
                if wanted_columns is None or normalize_column_name(c) in wanted_columns
            ]
        if not columns:
            yield pd.DataFrame()
            continue
        yield from _typed_member_with_services(services, generation, member, columns, chunksize)


def columns(path: str | Path, *, first_csv: bool = False):
    return columns_with_services(legacy_source_build_services(), path, first_csv=first_csv)


def columns_with_services(
    services: SourceBuildServices, path: str | Path, *, first_csv: bool = False
) -> list[str]:
    _, manifest = ensure_with_services(services, path)
    result = next(
        (
            m["columns"]
            for m in manifest["members"]
            if not first_csv or m["member"].lower().endswith(".csv")
        ),
        None,
    )
    if result is None:
        raise ValueError(f"No CSV file found in ZIP archive: {Path(path).name}")
    return result


def source_mtime(path: Path):
    _, manifest = ensure(path)
    return manifest["source_mtime_ns"] / 1e9
