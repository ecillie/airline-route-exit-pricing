"""Options of ``visualize --only route_exits``: where the reports are written."""

import argparse
import logging
from pathlib import Path

from ...visualizations import run_all as visualizations

logger = logging.getLogger(__name__)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Folder for each saved carrier level's text report and workbook.",
    )


def run(args: argparse.Namespace) -> None:
    written = visualizations.run_all(args.only, output_dir=args.output_dir)
    for path in written[args.only]:
        logger.info("Wrote %s", path.resolve())
