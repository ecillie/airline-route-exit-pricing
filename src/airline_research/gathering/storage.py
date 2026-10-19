"""Retention, explicit source recovery, and separate storage accounting.

Every source generation is permanent. Only known reader views and abandoned
staging paths are disposable. Lock files stay in place to preserve flock inodes.
"""

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import cache, store
from .domain import GatheringPaths
from .schemas import OperationRecord, PreparedSummary
from .services import LeaseLifecycle

VIEW_NAME = store.VIEW_NAME
GENERATION_NAME = store.GENERATION_NAME


@dataclass(slots=True, kw_only=True, frozen=True)
class StorageServices:
    paths: GatheringPaths
    lifecycle: LeaseLifecycle
    generations: store.GenerationStore
    retention: store.RetentionStore
    reserve_bytes: int


def legacy_storage_services() -> StorageServices:
    paths = cache.legacy_source_paths()
    return StorageServices(
        paths=paths.paths,
        lifecycle=cache.lease_lifecycle(),
        generations=cache.generation_store_with_paths(paths),
        retention=cache.retention_store_with_paths(paths),
        reserve_bytes=cache.RESERVE,
    )


def files_under(path):
    yield from store.files_under(Path(path))


def tree_bytes(path):
    return store.tree_bytes(Path(path))


def view_budget():
    return cache.retention_store().view_budget()


def _bundles():
    yield from cache.retention_store().bundles()


def _views():
    yield from cache.retention_store().views()


def _removable_view(path):
    return store.removable_view(path)


def trim_views(target, *, dry_run=False, removed=None, preserve_summaries=False):
    return cache.retention_store().trim_views(
        target,
        dry_run=dry_run,
        removed=removed,
        preserve_summaries=preserve_summaries,
    )


def read_operation_records(path: Path) -> dict[str, OperationRecord]:
    return store.read_operation_records(path)


def record_operation(kind, peak_bytes, reservation_bytes):
    cache.retention_store().record_operation(kind, peak_bytes, reservation_bytes)


def maintain(*, budget=None, clear_views=False, dry_run=True):
    return maintain_with_services(
        legacy_storage_services(),
        budget=budget,
        clear_views=clear_views,
        dry_run=dry_run,
    )


def maintain_with_services(
    services: StorageServices,
    *,
    budget: int | None = None,
    clear_views: bool = False,
    dry_run: bool = True,
) -> dict:
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("Reader-view budget must be a nonnegative integer")
    with services.lifecycle.lease(exclusive=True):
        target = services.retention.view_budget() if budget is None else budget
        removed = []
        remaining = services.retention.trim_views(
            0 if clear_views else target, dry_run=dry_run, removed=removed
        )
        abandoned = []
        for _, folder, generations in services.retention.bundles():
            for parent in [folder, *generations]:
                for path in sorted(parent.iterdir()):
                    staging = (
                        parent == folder
                        and path.name.startswith((".build_", ".download_", ".current_"))
                    ) or (
                        parent != folder
                        and path.name.startswith(".view_")
                        and not path.name.endswith(".lock")
                    )
                    if staging and not path.is_symlink():
                        abandoned.append(
                            {
                                "path": str(
                                    path.relative_to(services.paths.cache_root)
                                ),
                                "bytes": tree_bytes(path)
                                if path.is_dir()
                                else path.stat().st_size,
                            }
                        )
                        if not dry_run:
                            shutil.rmtree(path) if path.is_dir() else path.unlink()
        if budget is not None and not dry_run:
            work = store.local_file(services.paths.cache_root, ".policy.json")
            store.write_json(work, {"version": 1, "view_budget_bytes": budget})
            work.replace(services.paths.cache_root.joinpath("policy.json"))
            store.sync_directory(services.paths.cache_root)
        return {
            "dry_run": dry_run,
            "view_budget_bytes": target,
            "views_removed": removed,
            "reader_view_bytes_after": remaining,
            "abandoned_removed": abandoned,
            "source_generation_policy": "retain all; no expiry or pruning",
        }


def recover(path, generation):
    return recover_with_services(legacy_storage_services(), path, generation)


def recover_with_services(
    services: StorageServices, path: Path, generation: str
) -> dict:
    path = Path(path).resolve()
    folder = services.generations.resolve_bundle(path)
    if not GENERATION_NAME.fullmatch(generation):
        raise ValueError("Specify a generation name from --storage-report")
    with services.lifecycle.lease(exclusive=True):
        existing = services.generations.validate(path, generation, verify=True)
        if existing is None:
            raise ValueError(
                "Generation is corrupt, incompatible, or belongs to another source"
            )
        destination, manifest = existing
        if (
            path.is_file()
            and services.generations.sha256(path) != manifest["source_sha256"]
        ):
            raise ValueError(
                "Retained generation differs from the supplied local source archive"
            )
        store.publish_generation(folder, destination, manifest["source_path"])
        return {
            "source": manifest["source_path"],
            "generation": generation,
            "source_sha256": manifest["source_sha256"],
            "verified": True,
        }


def report(*, verify=False):
    return report_with_services(legacy_storage_services(), verify=verify)


def report_with_services(services: StorageServices, *, verify: bool = False) -> dict:
    paths = services.paths
    with services.lifecycle.lease(exclusive=True):
        totals = dict.fromkeys(
            (
                "source_bytes",
                "reader_view_bytes",
                "metadata_bytes",
                "temporary_bytes",
                "unclassified_bytes",
            ),
            0,
        )
        for file in files_under(paths.cache_root):
            rel = file.relative_to(paths.cache_root)
            parents = rel.parts[:-1]
            if any(
                p.startswith((".build_", ".download_"))
                or (p.startswith(".view_") and not p.endswith(".lock"))
                for p in parents
            ):
                category = "temporary_bytes"
            elif any(VIEW_NAME.fullmatch(p) for p in parents):
                category = "reader_view_bytes"
            elif GENERATION_NAME.fullmatch(file.parent.name) and re.fullmatch(
                r"member_\d+\.parquet", file.name
            ):
                category = "source_bytes"
            elif file.suffix == ".json" or file.name.endswith(".lock"):
                category = "metadata_bytes"
            else:
                category = "unclassified_bytes"
            totals[category] += file.stat().st_size
        sources = []
        current_source_bytes = 0
        for logical, folder, generations in services.retention.bundles():
            try:
                pointer = json.loads((folder / "current.json").read_text())
                current = pointer["generation"]
            except (OSError, ValueError, KeyError, TypeError):
                current = None
            revisions = []
            for generation in sorted(generations):
                valid = services.generations.validate(
                    logical, generation.name, verify=verify
                )
                if valid and generation.name == current:
                    current_source_bytes += sum(m["bytes"] for m in valid[1]["members"])
                revisions.append(
                    {
                        "generation": generation.name,
                        "current": generation.name == current,
                        "valid": valid is not None,
                        "source_sha256": valid[1]["source_sha256"] if valid else None,
                    }
                )
            sources.append(
                {
                    "source": paths.source_identity(logical),
                    "current": current,
                    "current_valid": services.generations.existing(logical) is not None
                    and any(r["current"] and r["valid"] for r in revisions),
                    "generations": revisions,
                }
            )
        summaries: list[PreparedSummary] = []
        for view in services.retention.views():
            try:
                spec = json.loads(store.local_file(view, "manifest.json").read_text())
                if "summary_identity" in spec:
                    summaries.append(
                        {
                            "name": spec["summary_identity"]["name"],
                            "path": str(view.relative_to(paths.cache_root)),
                            "bytes": tree_bytes(view),
                        }
                    )
            except (OSError, ValueError, KeyError, TypeError):
                pass
        operations = paths.cache_root.joinpath("operations.json")
        disk = shutil.disk_usage(paths.cache_root)
        return {
            "cache": totals,
            "total_cache_bytes": sum(totals.values()),
            "source_generations": {
                "current_valid_bytes": current_source_bytes,
                "retained_or_invalid_bytes": totals["source_bytes"]
                - current_source_bytes,
            },
            "view_budget_bytes": services.retention.view_budget(),
            "source_generation_policy": "retain all; no expiry or pruning",
            "prepared_summaries": {
                "bytes": sum(s["bytes"] for s in summaries),
                "included_in_reader_view_bytes": True,
                "entries": summaries,
            },
            "sources": sources,
            "checksums_verified": verify,
            "separate": {
                "benchmarks_bytes": tree_bytes(paths.root.joinpath("planning")),
                "exports_bytes": tree_bytes(paths.root.joinpath("output")),
                "manual_bytes": tree_bytes(paths.root.joinpath("data", "manual")),
                "legacy_source_bytes": tree_bytes(paths.root.joinpath("data", "raw"))
                + tree_bytes(paths.root.joinpath("data", "reference")),
            },
            "capacity": {
                "free_bytes": disk.free,
                "reserve_bytes": services.reserve_bytes,
                "available_above_reserve_bytes": max(
                    0, disk.free - services.reserve_bytes
                ),
            },
            "observed_builds": read_operation_records(operations),
            "measurement_note": "Logical file sizes, not allocated disk blocks. Peaks cover new instrumented builds only; preflight reservations include staging alongside retained data.",
        }
