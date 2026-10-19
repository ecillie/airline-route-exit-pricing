"""Orchestrate business-model source collection."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from .domain import DownloadOptions
from .policy import DownloadRequestPolicy


@runtime_checkable
class CollectSources(Protocol):
    def __call__(
        self,
        *,
        root: Path,
        start_year: int,
        end_year: int,
        datasets: Iterable[str],
        force: bool = False,
    ) -> dict[str, int]: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class DownloadDependencies:
    collect: CollectSources


def run_business_model_collection(
    options: DownloadOptions,
    dependencies: DownloadDependencies,
) -> dict[str, int]:
    if violation := DownloadRequestPolicy().find_violation(options):
        raise violation
    return dependencies.collect(
        root=options.root,
        start_year=options.start_year,
        end_year=options.end_year,
        datasets=options.datasets,
        force=options.force,
    )
