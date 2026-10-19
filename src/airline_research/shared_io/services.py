"""Discover and read BTS tables without depending on gathering storage."""

import zipfile
from collections.abc import Hashable, Iterable, Sequence
from pathlib import Path
from typing import IO, cast

import pandas as pd

from .domain import TableReaderOptions
from .repository import SourceStore
from .util import normalize_bts_column_name


def discover_source_files(
    inputs: Sequence[str | Path],
    *,
    label: str,
    store: SourceStore,
    options: TableReaderOptions,
) -> list[Path]:
    files: list[Path] = []
    for raw in inputs:
        path = Path(raw).expanduser()
        logical = store.registered(path) if path.suffix.lower() != ".zip" else []
        if path.is_dir():
            files.extend(
                candidate
                for candidate in path.rglob("*")
                if candidate.is_file()
                and candidate.name.lower().endswith(options.supported_suffixes)
                and not candidate.resolve().is_relative_to(store.cache_root)
            )
            files.extend(logical)
        elif path.is_file() or store.managed(path):
            files.append(path)
        elif logical:
            files.extend(logical)
        else:
            raise FileNotFoundError(f"{label} does not exist: {path}")
    unique = sorted({path.resolve() for path in files})
    if not unique:
        raise FileNotFoundError(f"No supported {label} files were found.")
    return unique


def selected_actual_columns(
    columns: Iterable[object], wanted_columns: set[str] | None
) -> list[object] | None:
    if wanted_columns is None:
        return None
    return [
        column
        for column in columns
        if normalize_bts_column_name(column) in wanted_columns
    ]


def read_csv_chunks(
    stream_or_path: str | Path | IO[bytes],
    *,
    wanted_columns: set[str] | None,
    chunksize: int,
) -> Iterable[pd.DataFrame]:
    usecols = None
    if wanted_columns is not None:
        header = pd.read_csv(stream_or_path, nrows=0)
        selected = selected_actual_columns(header.columns, wanted_columns)
        usecols = pd.Index(cast(list[Hashable], selected))
        if not isinstance(stream_or_path, (str, Path)):
            stream_or_path.seek(0)
    yield from pd.read_csv(
        stream_or_path,
        usecols=usecols,
        chunksize=chunksize,
        low_memory=False,
    )


def read_source_table_chunks(
    path: Path,
    *,
    wanted_columns: set[str] | None,
    chunksize: int,
    store: SourceStore,
) -> Iterable[pd.DataFrame]:
    if store.managed(path):
        yield from store.read_chunks(
            path, wanted_columns=wanted_columns, chunksize=chunksize
        )
        return
    lower = path.name.lower()
    if lower.endswith(".parquet"):
        frame = pd.read_parquet(path)
        selected = selected_actual_columns(frame.columns, wanted_columns)
        yield frame if selected is None else frame[selected]
        return
    if lower.endswith(".zip"):
        with zipfile.ZipFile(path) as archive:
            members = [
                name
                for name in archive.namelist()
                if name.lower().endswith((".csv", ".txt"))
                and not name.startswith("__MACOSX/")
            ]
            if not members:
                raise ValueError(f"No CSV/TXT member found in {path}")
            for member in members:
                with archive.open(member) as stream:
                    yield from read_csv_chunks(
                        stream,
                        wanted_columns=wanted_columns,
                        chunksize=chunksize,
                    )
        return
    yield from read_csv_chunks(
        path,
        wanted_columns=wanted_columns,
        chunksize=chunksize,
    )
