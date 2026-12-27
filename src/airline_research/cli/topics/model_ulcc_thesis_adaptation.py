"""``model --only ulcc_thesis_adaptation``: thesis checks on the fixed ULCC comparison."""

import argparse
import logging

from ...models.ulcc.thesis_adaptation import run_ulcc_thesis_adaptation
from ...util.parquet_tables import read_table

logger = logging.getLogger(__name__)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add nothing: the checks have no options."""


def run(args: argparse.Namespace) -> None:
    """Write the thesis tables and log the size of the sample behind them."""
    paths = run_ulcc_thesis_adaptation()
    base_dir = paths["fare_analysis_cells"].parents[2]
    chosen = read_table("ulcc/followup", "preselected_controls", base_dir=base_dir)
    fare_cells, airport_cells = (
        read_table("ulcc/thesis_adaptation", name, base_dir=base_dir)
        for name in ("fare_analysis_cells", "airport_demand_cells")
    )
    logger.info(
        "Selected %d exits, %d distinct controls, %d fare cells, %d demand cells.",
        chosen["stack_id"].nunique(),
        chosen["market"].nunique(),
        len(fare_cells),
        len(airport_cells),
    )
