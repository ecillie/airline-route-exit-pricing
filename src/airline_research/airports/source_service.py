"""Discover airport inputs and read only identifier columns."""

import zipfile
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import IO

import pandas as pd

from ..gathering import cache
from .master_download import normalize_column_name

SUPPORTED_SUFFIXES = (".csv", ".csv.gz", ".zip", ".parquet")
INPUT_FIELDS = frozenset(
    {
        "YEAR",
        "ORIGIN",
        "ORIGIN_AIRPORT",
        "ORIGIN_AIRPORT_ID",
        "ORIGIN_AIRPORT_SEQ_ID",
        "ORIGIN_CITY_MARKET_ID",
        "ORIGIN_CITY_NAME",
        "ORIGIN_STATE",
        "ORIGIN_STATE_ABR",
        "ORIGIN_COUNTRY",
        "DEST",
        "DESTINATION",
        "DEST_AIRPORT",
        "DEST_AIRPORT_ID",
        "DEST_AIRPORT_SEQ_ID",
        "DEST_CITY_MARKET_ID",
        "DEST_CITY_NAME",
        "DEST_STATE",
        "DEST_STATE_ABR",
        "DEST_COUNTRY",
        "AIRPORT_1",
        "AIRPORT_2",
    }
)


def discover_airport_inputs(inputs: Sequence[Path]) -> list[Path]:
    cache_root = cache.default_gathering_paths().cache_root
    files: list[Path] = []
    for path in inputs:
        path = path.expanduser()
        logical = cache.registered(path) if path.suffix.lower() != ".zip" else []
        if path.is_dir():
            files.extend(
                candidate
                for candidate in path.rglob("*")
                if candidate.is_file()
                and candidate.name.lower().endswith(SUPPORTED_SUFFIXES)
                and not candidate.resolve().is_relative_to(cache_root)
            )
            files.extend(logical)
        elif (
            path.is_file() and path.name.lower().endswith(SUPPORTED_SUFFIXES)
        ) or cache.managed(path):
            files.append(path)
        elif logical:
            files.extend(logical)
        else:
            raise FileNotFoundError(f"Input does not exist or is unsupported: {path}")
    result = sorted({path.resolve() for path in files})
    if not result:
        raise FileNotFoundError("No supported airport input files were found.")
    return result


def selected_input_columns(columns: Iterable[object]) -> list[object]:
    return [
        column for column in columns if normalize_column_name(column) in INPUT_FIELDS
    ]


def read_csv_chunks(
    stream: IO[bytes] | Path, *, chunksize: int
) -> Iterable[pd.DataFrame]:
    header = pd.read_csv(stream, nrows=0)
    selected = selected_input_columns(header.columns)
    if not isinstance(stream, Path):
        stream.seek(0)
    if not selected:
        return
    yield from pd.read_csv(
        stream,
        usecols=pd.Index(selected),
        chunksize=chunksize,
        low_memory=False,
    )


def read_airport_input_chunks(path: Path, *, chunksize: int) -> Iterable[pd.DataFrame]:
    if cache.managed(path):
        selected = selected_input_columns(cache.columns(path))
        if selected:
            yield from cache.read_chunks(
                path,
                exact_columns=[str(c).strip() for c in selected],
                chunksize=chunksize,
            )
        return
    lower = path.name.lower()
    if lower.endswith(".parquet"):
        frame = pd.read_parquet(path)
        selected = selected_input_columns(frame.columns)
        if selected:
            yield frame[selected]
        return
    if lower.endswith(".zip"):
        with zipfile.ZipFile(path) as archive:
            for member in archive.namelist():
                if not member.lower().endswith((".csv", ".txt")):
                    continue
                with archive.open(member) as stream:
                    yield from read_csv_chunks(stream, chunksize=chunksize)
        return
    yield from read_csv_chunks(path, chunksize=chunksize)


def load_master_coordinate(path: Path) -> pd.DataFrame:
    if cache.managed(path):
        master = next(cache.read_chunks(path, chunksize=None))
    else:
        with zipfile.ZipFile(path) as archive:
            member = next(
                name
                for name in archive.namelist()
                if name.lower().endswith((".csv", ".txt"))
            )
            with archive.open(member) as stream:
                master = pd.read_csv(stream, low_memory=False)
    master.columns = [normalize_column_name(column) for column in master.columns]
    for column in (
        "AIRPORT_SEQ_ID",
        "AIRPORT_ID",
        "AIRPORT_WAC",
        "AIRPORT_STATE_FIPS",
        "CITY_MARKET_ID",
        "AIRPORT_IS_CLOSED",
        "AIRPORT_IS_LATEST",
    ):
        master[column] = pd.to_numeric(master[column], errors="coerce").astype("Int64")
    for column in ("LATITUDE", "LONGITUDE"):
        master[column] = pd.to_numeric(master[column], errors="coerce")
    for column in (
        "AIRPORT",
        "AIRPORT_COUNTRY_CODE_ISO",
        "AIRPORT_STATE_CODE",
    ):
        master[column] = master[column].astype("string").str.strip().str.upper()
    return master
