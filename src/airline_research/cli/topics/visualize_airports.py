"""Options of ``visualize --only airports``: the raw folders read and the files written."""

import argparse
import logging
from pathlib import Path

from ...airports.domain import AirportLocationOptions, airport_options_from_namespace
from ...visualizations.airports import write_airport_reports

logger = logging.getLogger(__name__)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    defaults = AirportLocationOptions()
    parser.add_argument(
        "--input",
        nargs="+",
        type=Path,
        default=list(defaults.inputs),
        help=(
            "Input folders named t100 or db1b, each with a manifest. "
            "Defaults to data/raw/t100 and data/raw/db1b."
        ),
    )
    parser.add_argument(
        "--master-folder",
        type=Path,
        default=defaults.master_folder,
        help="Folder holding the recorded official BTS Master Coordinate Parquet file.",
    )
    parser.add_argument(
        "--output", type=Path, default=defaults.output, help="Airport locations workbook."
    )
    parser.add_argument(
        "--diagnostics", type=Path, default=defaults.diagnostics, help="Diagnostics JSON file."
    )
    parser.add_argument(
        "--chunksize",
        type=int,
        default=defaults.chunksize,
        help="Rows read from an input file at a time.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return an error after writing outputs if any location is missing.",
    )


def run(args: argparse.Namespace) -> None:
    for path in write_airport_reports(airport_options_from_namespace(args)):
        logger.info("Wrote %s", path.resolve())
