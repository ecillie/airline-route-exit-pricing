#!/usr/bin/env python3
"""Build an airport-location dimension for the route-level DiD datasets.

The script discovers every origin and destination in the supplied BTS files,
downloads (or reuses) the official BTS Master Coordinate table, and writes one
row per stable BTS AirportID. Airport codes are used only when an input does
not contain a BTS identifier.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import requests

from airline_research.airports import (
    cli,
    dimension,
    observations,
    source_service,
)
from airline_research.airports.domain import (
    airport_options_from_namespace as airport_options_from_namespace,
)
from airline_research.airports.observations import (
    normalize_column_name as normalize_column_name,
)
from airline_research.airports.policy import AirportChunkPolicy as AirportChunkPolicy
from airline_research.airports.source_service import AirportSource
from airline_research.airports.use_cases import (
    AirportDependencies as AirportDependencies,
)
from airline_research.airports.use_cases import (
    run_airport_location_analysis as run_airport_location_analysis,
)

BTS_MASTER_URL = dimension.BTS_MASTER_URL
EndpointFields = observations.EndpointFields
ENDPOINTS = observations.ENDPOINTS
airport_key_from_id = dimension.airport_key_from_id
report_airport_discovery = cli.report_airport_discovery
report_airport_master = cli.report_airport_master


def download_master_coordinate(folder: Path, *, refresh: bool = False) -> str:
    return source_service.download_master_coordinate(folder, refresh=refresh)


def discover_files(inputs: Sequence[Path]) -> list[AirportSource]:
    return source_service.discover_airport_sources(inputs)


def collect_observed_airports(
    sources: Sequence[AirportSource], *, chunksize: int
) -> tuple[pd.DataFrame, int]:
    return observations.collect_observed_airports(sources, chunksize=chunksize)


def load_master_coordinate(folder: Path) -> pd.DataFrame:
    return source_service.load_master_coordinate(folder)


def build_airport_dimension(
    observed: pd.DataFrame, master: pd.DataFrame, *, retrieved_at: str
) -> pd.DataFrame:
    return dimension.build_airport_dimension(observed, master, retrieved_at=retrieved_at)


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
        requests.RequestException,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
