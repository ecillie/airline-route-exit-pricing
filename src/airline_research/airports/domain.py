"""Typed options for airport-location collection."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path

from ..util.paths import outputs_dir


@dataclass(slots=True, frozen=True)
class AirportLocationOptions:
    inputs: tuple[Path, ...] = (Path("data/raw/t100"), Path("data/raw/db1b"))
    master_folder: Path = Path("data/raw/airports")
    refresh_master: bool = False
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
        refresh_master=args.refresh_master,
        output=args.output,
        diagnostics=args.diagnostics,
        chunksize=args.chunksize,
        strict=args.strict,
    )
