#!/usr/bin/env python3
"""Build an airport-location dimension for the route-level DiD datasets.

The script discovers every origin and destination in the supplied BTS files,
downloads (or reuses) the official BTS Master Coordinate table, and writes one
row per stable BTS AirportID. Airport codes are used only when an input does
not contain a BTS identifier.
"""

import argparse
import sys
import zipfile
from collections.abc import Iterable, Sequence
from pathlib import Path

import pandas as pd
import requests

from airline_research.airports import (
    acquisition,
    cli,
    dimension,
    observations,
    source_service,
)
from airline_research.airports.domain import (
    airport_options_from_namespace as airport_options_from_namespace,
)
from airline_research.airports.master_download import BTS_FORM_URL as BTS_FORM_URL
from airline_research.airports.master_download import MASTER_FIELDS as MASTER_FIELDS
from airline_research.airports.master_download import (
    MasterDownloadDependencies as MasterDownloadDependencies,
)
from airline_research.airports.master_download import (
    default_form_params as default_form_params,
)
from airline_research.airports.master_download import (
    download_raw_master_coordinate as download_raw_master_coordinate,
)
from airline_research.airports.master_download import (
    hidden_fields,
    valid_master_archive,
)
from airline_research.airports.master_download import (
    normalize_column_name as normalize_master_column_name,
)
from airline_research.airports.policy import AirportChunkPolicy as AirportChunkPolicy
from airline_research.airports.source_service import INPUT_FIELDS as INPUT_FIELDS
from airline_research.airports.source_service import (
    SUPPORTED_SUFFIXES as SUPPORTED_SUFFIXES,
)
from airline_research.airports.use_cases import (
    AirportDependencies as AirportDependencies,
)
from airline_research.airports.use_cases import (
    run_airport_location_analysis as run_airport_location_analysis,
)

BTS_FORM_PARAMS = acquisition.BTS_FORM_PARAMS
BTS_MASTER_URL = dimension.BTS_MASTER_URL
EndpointFields = observations.EndpointFields
ENDPOINTS = observations.ENDPOINTS
MasterArchiveFetch = acquisition.MasterArchiveFetch
ObservedEvidenceFetch = observations.ObservedEvidenceFetch
master_download_dependencies = acquisition.master_download_dependencies
airport_key_from_id = dimension.airport_key_from_id
get_airport_master_mtime = cli.get_airport_master_mtime
report_airport_discovery = cli.report_airport_discovery
report_airport_master = cli.report_airport_master


def normalize_column_name(value: object) -> str:
    return normalize_master_column_name(value)


def _hidden_fields(page: str) -> dict[str, str]:
    return hidden_fields(page)


def _valid_master_archive(path: Path) -> bool:
    return valid_master_archive(path, fields=MASTER_FIELDS)


def download_master_coordinate(destination: Path, *, refresh: bool = False) -> str:
    return acquisition.download_master_coordinate(destination, refresh=refresh)


def discover_files(inputs: Sequence[Path]) -> list[Path]:
    return source_service.discover_airport_inputs(inputs)


def read_input_chunks(path: Path, *, chunksize: int) -> Iterable[pd.DataFrame]:
    yield from source_service.read_airport_input_chunks(path, chunksize=chunksize)


def collect_observed_airports(
    files: Sequence[Path], *, chunksize: int
) -> tuple[pd.DataFrame, int]:
    return observations.collect_observed_airports(files, chunksize=chunksize)


def load_master_coordinate(path: Path) -> pd.DataFrame:
    return source_service.load_master_coordinate(path)


def build_airport_dimension(
    observed: pd.DataFrame, master: pd.DataFrame, *, retrieved_at: str
) -> pd.DataFrame:
    return dimension.build_airport_dimension(
        observed, master, retrieved_at=retrieved_at
    )


def build_parser() -> argparse.ArgumentParser:
    return cli.build_parser()


def main(argv: list[str] | None = None) -> int:
    return cli.main(argv)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        FileNotFoundError,
        ValueError,
        RuntimeError,
        zipfile.BadZipFile,
        requests.RequestException,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
