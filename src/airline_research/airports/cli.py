"""Command-line boundary for BTS airport-location analysis."""

import argparse
import json
import sys
import zipfile
from pathlib import Path

import requests

from ..ingestion.common.gathering import cache
from . import acquisition, dimension, observations, source_service
from .domain import airport_options_from_namespace
from .policy import AirportChunkPolicy
from .use_cases import AirportDependencies, run_airport_location_analysis


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Collect airports used by BTS route data and attach official BTS "
            "Master Coordinate locations."
        )
    )
    parser.add_argument(
        "--input",
        nargs="+",
        type=Path,
        default=[Path("data/raw/t100"), Path("data/raw/db1b")],
        help=(
            "Input folders named t100 or db1b, each with a manifest. "
            "Defaults to data/raw/t100 and data/raw/db1b."
        ),
    )
    parser.add_argument(
        "--master-cache",
        type=Path,
        default=Path("data/reference/bts_master_coordinate.zip"),
        help="Cached official BTS Master Coordinate ZIP.",
    )
    parser.add_argument(
        "--refresh-master",
        action="store_true",
        help="Redownload the BTS Master Coordinate table even when cached.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("output/airport_locations.csv"),
    )
    parser.add_argument(
        "--diagnostics",
        type=Path,
        default=Path("output/airport_locations_diagnostics.json"),
    )
    parser.add_argument("--chunksize", type=int, default=250_000)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return an error after writing outputs if any location is missing.",
    )
    return parser


def get_airport_master_mtime(path: Path) -> float:
    return cache.source_mtime(path) if cache.managed(path) else path.stat().st_mtime


def report_airport_discovery(file_count: int) -> None:
    print(f"Found {file_count} input period files.")


def report_airport_master(action: str, path: Path) -> None:
    print(f"BTS Master Coordinate: {action} {path}")


def main(argv: list[str] | None = None) -> int:
    options = airport_options_from_namespace(build_parser().parse_args(argv))
    if violation := AirportChunkPolicy(options=options).find_violation():
        raise violation
    dependencies = AirportDependencies(
        discover=source_service.discover_airport_sources,
        download_master=acquisition.download_master_coordinate,
        collect=observations.collect_observed_airports,
        load_master=source_service.load_master_coordinate,
        source_mtime=get_airport_master_mtime,
        build_dimension=dimension.build_airport_dimension,
        report_discovery=report_airport_discovery,
        report_master=report_airport_master,
    )
    airports, file_count, rows_scanned, master_action = run_airport_location_analysis(
        options, dependencies
    )

    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.diagnostics.parent.mkdir(parents=True, exist_ok=True)
    airports.to_csv(options.output, index=False)
    status_counts = {
        str(key): int(value) for key, value in airports["location_status"].value_counts().items()
    }
    diagnostics = {
        "airport_rows": int(len(airports)),
        "input_files": file_count,
        "input_rows_scanned": int(rows_scanned),
        "location_status": status_counts,
        "master_coordinate_action": master_action,
        "master_coordinate_cache": str(options.master_cache.resolve()),
        "output": str(options.output.resolve()),
        "note": (
            "source_record_count counts endpoint rows in source files; it is an "
            "audit statistic, not a passenger or flight measure."
        ),
    }
    options.diagnostics.write_text(
        json.dumps(diagnostics, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(diagnostics, indent=2, sort_keys=True))
    if options.strict and status_counts.get("matched", 0) != len(airports):
        raise RuntimeError("At least one airport lacks a validated location.")
    return 0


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
