"""Options of ``visualize --only scoring``: the folder the workbook and diagnostics go in."""

import argparse
import logging
from pathlib import Path

from ...util.paths import outputs_dir
from ...visualizations.scoring import OUTPUT_FOLDER, write_scoring_reports

logger = logging.getLogger(__name__)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=outputs_dir() / OUTPUT_FOLDER,
        help="Folder for the scoring workbook and diagnostics.json.",
    )


def run(args: argparse.Namespace) -> None:
    for path in write_scoring_reports(args.output_dir.expanduser()):
        logger.info("Wrote %s", path.resolve())
