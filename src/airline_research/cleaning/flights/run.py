"""Write the flights final prep table from the ingested sources."""

from pathlib import Path

from ...util.paths import raw_dir
from ..output import write_table
from .merge import flight_pipeline


def run_flights(
    *,
    raw_folder: str | Path | None = None,
    base_dir: Path | None = None,
) -> dict[str, Path]:
    """Write the merged route-quarters and return the table's path.

    The sources are read from ``on_time``, ``t100`` and ``db1b`` under ``raw_folder``, which
    defaults to ``raw_dir()``, over the periods ``flight_pipeline`` covers, and ``base_dir``
    defaults to ``cleaned_dir()``. Nothing is downloaded. The table is written after all the
    preparation succeeds, so a failure leaves the earlier file as it was.
    """
    raw = raw_dir() if raw_folder is None else Path(raw_folder)
    table = "route_quarters"
    return {table: write_table(flight_pipeline(raw), "flights", table, base_dir=base_dir)}
