"""Orchestrate business-model source collection."""

from collections.abc import Callable
from dataclasses import dataclass

from .domain import DownloadOptions
from .policy import DownloadRequestPolicy

type CollectSources = Callable[..., dict[str, int]]


@dataclass(slots=True, frozen=True)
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
