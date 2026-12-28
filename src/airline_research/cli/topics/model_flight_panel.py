"""Options of ``model --only flight_panel``, the flight, exit and carrier-type panel."""

import argparse
import logging
from pathlib import Path

from ...models.flight_panel import EXIT_SOURCE_NOTE, build_flight_panel

logger = logging.getLogger(__name__)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--raw-data-dir",
        type=Path,
        help=(
            "Raw data folder, On-Time included (default: data/raw, with On-Time from the "
            f"shared volume); applies to flights only. {EXIT_SOURCE_NOTE}"
        ),
    )
    parser.add_argument(
        "--score-path",
        type=Path,
        help=(
            "Carrier score table "
            "(default: data/models/business_model/carrier_spectrum_scores.parquet)."
        ),
    )
    parser.add_argument(
        "--output-path",
        type=Path,
        help="Panel Parquet file (default: data/models/flight_panel/flight_panel.parquet).",
    )
    parser.add_argument(
        "--diagnostics-dir",
        type=Path,
        help="Diagnostics folder (default: outputs/flight_panel).",
    )


def run(args: argparse.Namespace) -> None:
    """Write the panel and its diagnostics."""
    paths = build_flight_panel(
        raw_data_dir=args.raw_data_dir,
        score_path=args.score_path,
        output_path=args.output_path,
        diagnostics_dir=args.diagnostics_dir,
    )
    logger.info("Wrote the flight panel to %s", paths["flight_panel"].resolve())
    logger.info("Wrote diagnostics to %s", paths["diagnostics"].parent.resolve())
