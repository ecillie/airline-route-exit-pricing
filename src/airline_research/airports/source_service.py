"""Discover airport input folders and load the master coordinate table."""

import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..ingestion.common.gathering import cache
from ..ingestion.common.manifest import read_manifest
from .master_download import normalize_column_name

SOURCE_LABELS = ("t100", "db1b")


@dataclass(slots=True, frozen=True)
class AirportSource:
    label: str
    folder: Path
    periods: tuple[str, ...]


def discover_airport_sources(inputs: Sequence[Path]) -> list[AirportSource]:
    sources: list[AirportSource] = []
    for folder in inputs:
        folder = folder.expanduser()
        label = folder.name.lower()
        if label not in SOURCE_LABELS:
            raise ValueError(
                f"Input folder {folder} is not a supported source; "
                f"name it {' or '.join(SOURCE_LABELS)}."
            )
        periods = tuple(sorted(read_manifest(folder)))
        if not periods:
            raise FileNotFoundError(f"No downloaded periods found in input folder {folder}.")
        sources.append(AirportSource(label=label, folder=folder, periods=periods))
    return sources


def load_master_coordinate(path: Path) -> pd.DataFrame:
    if cache.managed(path):
        master = next(cache.read_chunks(path, chunksize=None))
    else:
        with zipfile.ZipFile(path) as archive:
            member = next(
                name for name in archive.namelist() if name.lower().endswith((".csv", ".txt"))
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
