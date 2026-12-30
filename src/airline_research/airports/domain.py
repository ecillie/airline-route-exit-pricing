"""Typed options for airport-location collection."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path

from ..util.paths import outputs_dir


@dataclass(slots=True, frozen=True)
class AirportLocationOptions:
    output: Path = field(default_factory=lambda: outputs_dir() / "airport_locations.xlsx")
    diagnostics: Path = field(
        default_factory=lambda: outputs_dir() / "airport_locations_diagnostics.json"
    )
    chunksize: int = 250_000
    strict: bool = False


def airport_options_from_namespace(args: argparse.Namespace) -> AirportLocationOptions:
    return AirportLocationOptions(
        output=args.output,
        diagnostics=args.diagnostics,
        chunksize=args.chunksize,
        strict=args.strict,
    )
