"""Injected dispatch for gathering and storage operations."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from .domain import GatheringAction, GatheringOptions


@runtime_checkable
class EnsureSource(Protocol):
    def __call__(self, path: Path, *, force: bool = False) -> tuple[Path, dict]: ...


@runtime_checkable
class ReportStorage(Protocol):
    def __call__(self, *, verify: bool = False) -> dict: ...


@runtime_checkable
class MaintainStorage(Protocol):
    def __call__(
        self,
        *,
        budget: int | None = None,
        clear_views: bool = False,
        dry_run: bool = True,
    ) -> dict: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class GatheringDependencies:
    root: Path
    registered: Callable[[Path], list[Path]]
    ensure: EnsureSource
    report: ReportStorage
    maintain: MaintainStorage
    recover: Callable[[Path, str], dict]
    display_storage: Callable[[dict], None]
    display_progress: Callable[[int, int, Path], None]
    display_source: Callable[[Path, dict], None]


def run_gathering_command(
    options: GatheringOptions, dependencies: GatheringDependencies
) -> ValueError | None:
    action = options.action
    if action in (GatheringAction.REPORT, GatheringAction.MAINTAIN):
        if len(options.inputs) > 0:
            return ValueError(
                "Storage reporting and maintenance operate on the whole reader cache; omit input paths"
            )
        result = (
            dependencies.report(verify=options.verify)
            if action == GatheringAction.REPORT
            else dependencies.maintain(
                budget=options.view_budget_bytes,
                clear_views=options.clear_views,
                dry_run=options.apply is False,
            )
        )
        dependencies.display_storage(result)
        return None
    if action == GatheringAction.RECOVER:
        if len(options.inputs) != 1 or options.inputs[0].suffix.lower() != ".zip":
            return ValueError("--recover requires exactly one logical source ZIP path")
        generation = options.recover
        assert generation is not None
        dependencies.display_storage(
            dependencies.recover(options.inputs[0], generation)
        )
        return None
    selected = (
        options.inputs
        if len(options.inputs) > 0
        else (
            dependencies.root.joinpath("data/raw"),
            dependencies.root.joinpath("data/reference"),
        )
    )
    paths: set[Path] = set()
    for source in selected:
        discovered = (
            (source.resolve(),)
            if source.suffix.lower() == ".zip"
            else dependencies.registered(source)
        )
        paths.update(discovered)
    ordered = sorted(paths)
    if len(ordered) == 0:
        return ValueError("No registered source periods were selected")
    for index, source in enumerate(ordered, 1):
        dependencies.display_progress(index, len(ordered), source)
        generation, manifest = dependencies.ensure(source, force=options.force)
        dependencies.display_source(generation, manifest)
    return None
