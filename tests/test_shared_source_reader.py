"""Shared readers accept a source-store adapter without gathering imports."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from airline_research.shared_io.domain import TableReaderOptions
from airline_research.shared_io.services import (
    discover_source_files,
    read_source_table_chunks,
)


@dataclass(slots=True, kw_only=True, frozen=True)
class ExampleSourceStore:
    cache_root: Path
    catalog_directory: Path
    logical: tuple[Path, ...]
    managed_source: Path

    def registered(self, directory: Path) -> list[Path]:
        return list(self.logical) if directory == self.catalog_directory else []

    def managed(self, path: Path) -> bool:
        return path == self.managed_source

    def read_chunks(
        self,
        path: Path,
        *,
        wanted_columns: set[str] | None,
        chunksize: int,
    ) -> Iterable[pd.DataFrame]:
        assert path == self.managed_source
        assert wanted_columns == {"CODE"}
        assert chunksize == 2
        return iter((pd.DataFrame({"CODE": ["managed"]}),))


class TestSharedSourceReader:
    def test_discovery_merges_logical_files_and_excludes_cache(
        self, tmp_path: Path
    ) -> None:
        directory = tmp_path / "sources"
        directory.mkdir()
        csv_path = directory / "sample.csv"
        csv_path.write_text("CODE\nA\n")
        cache_root = directory / "cache"
        cache_root.mkdir()
        (cache_root / "view.csv").write_text("CODE\nold\n")
        logical = tmp_path / "missing_managed.zip"
        store = ExampleSourceStore(
            cache_root=cache_root,
            catalog_directory=directory,
            logical=(logical,),
            managed_source=logical,
        )

        paths = discover_source_files(
            (directory, csv_path),
            label="example",
            store=store,
            options=TableReaderOptions(),
        )

        assert paths == sorted((csv_path.resolve(), logical.resolve()))

    def test_managed_reader_uses_injected_store(self, tmp_path: Path) -> None:
        logical = tmp_path / "virtual.zip"
        store = ExampleSourceStore(
            cache_root=tmp_path / "cache",
            catalog_directory=tmp_path,
            logical=(logical,),
            managed_source=logical,
        )

        frames = list(
            read_source_table_chunks(
                logical,
                wanted_columns={"CODE"},
                chunksize=2,
                store=store,
            )
        )

        assert len(frames) == 1
        assert frames[0]["CODE"].tolist() == ["managed"]
