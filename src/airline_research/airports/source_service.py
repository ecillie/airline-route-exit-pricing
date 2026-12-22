"""Discover airport input folders and load the master coordinate table."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..ingestion.airports import download_master, read_master
from ..ingestion.airports.download import PERIOD as MASTER_PERIOD
from ..ingestion.common.manifest import read_manifest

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


def download_master_coordinate(folder: Path, *, refresh: bool = False) -> str:
    """Fetch the master when it is not recorded (or on refresh); report what happened."""
    return "downloaded" if download_master(folder, refresh=refresh) else "reused"


def master_retrieved_at(folder: Path) -> str:
    """Return the ISO timestamp the recorded master file was downloaded."""
    record = read_manifest(folder).get(MASTER_PERIOD)
    if record is None:
        raise ValueError(f"The airports master is not in the manifest of {folder}.")
    return record.downloaded_at


def load_master_coordinate(folder: Path) -> pd.DataFrame:
    master = read_master(folder)
    for column in master.columns[master.dtypes.eq(object)]:
        master[column] = master[column].mask(master[column].eq(""))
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
