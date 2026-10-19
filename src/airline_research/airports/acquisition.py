"""Connect BTS Master Coordinate downloads to the gathering cache."""

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

import requests

from ..gathering import cache
from .master_download import (
    BTS_FORM_URL,
    MASTER_FIELDS,
    MasterDownloadDependencies,
    default_form_params,
    download_raw_master_coordinate,
)

BTS_FORM_PARAMS = MappingProxyType(default_form_params())


@dataclass(slots=True, kw_only=True, frozen=True)
class MasterArchiveFetch:
    dependencies: MasterDownloadDependencies

    def __call__(self, destination: Path) -> None:
        download_raw_master_coordinate(
            destination, refresh=True, dependencies=self.dependencies
        )


def master_download_dependencies() -> MasterDownloadDependencies:
    return MasterDownloadDependencies(
        open_session=requests.Session,
        guard_capacity=cache.guard_download,
        form_url=BTS_FORM_URL,
        form_params=tuple(BTS_FORM_PARAMS.items()),
        fields=MASTER_FIELDS,
    )


def download_master_coordinate(destination: Path, *, refresh: bool = False) -> str:
    dependencies = master_download_dependencies()
    if cache.managed(destination):
        reused = cache.cached(destination) and not refresh
        cache.ensure(
            destination,
            force=refresh,
            fetch=MasterArchiveFetch(dependencies=dependencies),
        )
        return "reused" if reused else "downloaded"
    return download_raw_master_coordinate(
        destination, refresh=refresh, dependencies=dependencies
    )
