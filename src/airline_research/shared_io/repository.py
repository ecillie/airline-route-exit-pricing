"""Source-store interface used by shared readers."""

from collections.abc import Iterable
from pathlib import Path
from typing import Protocol, runtime_checkable

import pandas as pd


@runtime_checkable
class SourceStore(Protocol):
    @property
    def cache_root(self) -> Path: ...

    def registered(self, directory: Path) -> list[Path]: ...

    def managed(self, path: Path) -> bool: ...

    def read_chunks(
        self,
        path: Path,
        *,
        wanted_columns: set[str] | None,
        chunksize: int,
    ) -> Iterable[pd.DataFrame]: ...
