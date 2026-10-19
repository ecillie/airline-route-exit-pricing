"""Adapt the gathering cache to shared source readers."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

import pandas as pd

from . import cache
from .services import SourcePathService


@runtime_checkable
class SourceChunkReader(Protocol):
    def __call__(
        self,
        path: Path,
        *,
        wanted_columns: set[str] | None,
        chunksize: int,
    ) -> Iterable[pd.DataFrame]: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class BoundSourceChunkReader:
    services: cache.SourceBuildServices

    def __call__(
        self,
        path: Path,
        *,
        wanted_columns: set[str] | None,
        chunksize: int,
    ) -> Iterable[pd.DataFrame]:
        return cache.read_chunks_with_services(
            self.services,
            path,
            wanted_columns=wanted_columns,
            chunksize=chunksize,
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class GatheringSourceStore:
    paths: SourcePathService
    read_source_chunks: SourceChunkReader

    @property
    def cache_root(self) -> Path:
        return self.paths.paths.cache_root

    def registered(self, directory: Path) -> list[Path]:
        return self.paths.registered(directory)

    def managed(self, path: Path) -> bool:
        return self.paths.managed(path)

    def read_chunks(
        self,
        path: Path,
        *,
        wanted_columns: set[str] | None,
        chunksize: int,
    ) -> Iterable[pd.DataFrame]:
        return self.read_source_chunks(
            path, wanted_columns=wanted_columns, chunksize=chunksize
        )


def gathering_source_store() -> GatheringSourceStore:
    return gathering_source_store_with_services(cache.legacy_source_build_services())


def gathering_source_store_with_services(
    services: cache.SourceBuildServices,
) -> GatheringSourceStore:
    return GatheringSourceStore(
        paths=services.paths,
        read_source_chunks=BoundSourceChunkReader(services=services),
    )
