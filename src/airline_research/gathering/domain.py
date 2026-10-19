"""Typed request values for the gathering command."""

import argparse
from dataclasses import dataclass
from enum import StrEnum, auto
from pathlib import Path


class GatheringAction(StrEnum):
    GATHER = auto()
    REPORT = auto()
    MAINTAIN = auto()
    RECOVER = auto()


@dataclass(slots=True, kw_only=True, frozen=True)
class GatheringOptions:
    inputs: tuple[Path, ...] = ()
    force: bool = False
    storage_report: bool = False
    maintain: bool = False
    recover: str | None = None
    verify: bool = False
    view_budget_mib: int | None = None
    clear_views: bool = False
    apply: bool = False

    @property
    def recovery_requested(self) -> bool:
        return self.recover is not None and len(self.recover) > 0

    @property
    def action(self) -> GatheringAction:
        if self.storage_report:
            return GatheringAction.REPORT
        if self.maintain:
            return GatheringAction.MAINTAIN
        if self.recovery_requested:
            return GatheringAction.RECOVER
        return GatheringAction.GATHER

    @property
    def view_budget_bytes(self) -> int | None:
        if self.view_budget_mib is None:
            return None
        return self.view_budget_mib * 1024**2


@dataclass(slots=True, kw_only=True, frozen=True)
class GatheringPaths:
    root: Path
    raw_root: Path
    cache_root: Path

    @property
    def build_lock(self) -> Path:
        return self.cache_root.joinpath(".build.lock")

    @property
    def master_coordinate(self) -> Path:
        return self.root.joinpath("data", "reference", "bts_master_coordinate.zip")

    def source_identity(self, path: Path) -> str:
        return str(path.relative_to(self.root))


def gathering_options_from_namespace(args: argparse.Namespace) -> GatheringOptions:
    return GatheringOptions(
        inputs=tuple(args.inputs),
        force=args.force,
        storage_report=args.storage_report,
        maintain=args.maintain,
        recover=args.recover,
        verify=args.verify,
        view_budget_mib=args.view_budget_mib,
        clear_views=args.clear_views,
        apply=args.apply,
    )
