"""Typed options for airport-location collection."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path

from ..util.paths import outputs_dir, raw_dir


@dataclass(slots=True, frozen=True)
class AirportLocationOptions:
    inputs: tuple[Path, ...] = field(
        default_factory=lambda: (raw_dir() / "t100", raw_dir() / "db1b")
    )
    master_folder: Path = field(default_factory=lambda: raw_dir() / "airports")
    output: Path = field(default_factory=lambda: outputs_dir() / "airport_locations.xlsx")
    diagnostics: Path = field(
        default_factory=lambda: outputs_dir() / "airport_locations_diagnostics.json"
    )
    chunksize: int = 250_000
    strict: bool = False


def airport_options_from_namespace(args: argparse.Namespace) -> AirportLocationOptions:
    return AirportLocationOptions(
        inputs=tuple(args.input),
        master_folder=args.master_folder,
        output=args.output,
        diagnostics=args.diagnostics,
        chunksize=args.chunksize,
        strict=args.strict,
    )
