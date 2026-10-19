"""Cross-argument validation for the gathering command."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .domain import GatheringOptions, GatheringPaths


@dataclass(slots=True, kw_only=True, frozen=True)
class GatheringRequestPolicy:
    options: GatheringOptions

    def find_violation(self) -> ValueError | None:
        options = self.options
        if options.force and (
            options.storage_report or options.maintain or options.recovery_requested
        ):
            return ValueError("--force is only valid when gathering sources")
        if options.verify and not options.storage_report:
            return ValueError("--verify requires --storage-report")
        if (
            options.apply or options.clear_views or options.view_budget_mib is not None
        ) and not options.maintain:
            return ValueError(
                "--apply, --clear-views and --view-budget-mib require --maintain"
            )
        if options.view_budget_mib is not None and options.view_budget_mib < 0:
            return ValueError("--view-budget-mib must be nonnegative")
        return None


@dataclass(slots=True, kw_only=True, frozen=True)
class CapacityPolicy:
    reserve_bytes: int
    free_bytes: Callable[[Path], int]

    def find_violation(self, path: Path, additional: int = 0) -> OSError | None:
        ancestor = path
        while not ancestor.exists():
            ancestor = ancestor.parent
        if self.free_bytes(ancestor) >= self.reserve_bytes + additional:
            return None
        return OSError(
            "Parquet gathering requires at least 5 GiB free space; no old inputs are removed"
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class ManagedSourcePolicy:
    paths: GatheringPaths

    def accepts(self, path: Path) -> bool:
        candidate = path.resolve()
        return candidate.suffix.lower() == ".zip" and (
            candidate.is_relative_to(self.paths.raw_root.resolve())
            or candidate == self.paths.master_coordinate.resolve()
        )
