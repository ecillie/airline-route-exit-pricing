"""Typed options for airport-location collection."""

import argparse
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class AirportLocationOptions:
    inputs: tuple[Path, ...] = (Path("data/raw/t100"), Path("data/raw/db1b"))
    master_cache: Path = Path("data/reference/bts_master_coordinate.zip")
    refresh_master: bool = False
    output: Path = Path("output/airport_locations.csv")
    diagnostics: Path = Path("output/airport_locations_diagnostics.json")
    chunksize: int = 250_000
    strict: bool = False


def airport_options_from_namespace(args: argparse.Namespace) -> AirportLocationOptions:
    return AirportLocationOptions(
        inputs=tuple(args.input),
        master_cache=args.master_cache,
        refresh_master=args.refresh_master,
        output=args.output,
        diagnostics=args.diagnostics,
        chunksize=args.chunksize,
        strict=args.strict,
    )
