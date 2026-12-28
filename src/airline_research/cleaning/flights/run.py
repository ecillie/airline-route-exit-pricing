"""Write the flights final prep table from the ingested sources."""

from pathlib import Path

from ...util.paths import raw_dir
from ..on_time import on_time_folder
from ..output import write_table
from .merge import flight_pipeline


def run_flights(
    *,
    raw_folder: str | Path | None = None,
    base_dir: Path | None = None,
    on_time_dir: Path | None = None,
) -> dict[str, Path]:
    """Write the merged route-quarters and return the table's path.

    On-Time is read from ``on_time_dir``, or else from ``on_time`` under ``raw_folder``; with
    neither, it is fetched from the shared volume. ``t100`` and ``db1b`` are read under
    ``raw_folder``, which defaults to ``raw_dir()``. The periods are those ``flight_pipeline``
    covers, and ``base_dir`` defaults to ``cleaned_dir()``. The table is written after all the
    preparation succeeds, so a failure leaves the earlier file as it was.
    """
    raw = raw_dir() if raw_folder is None else Path(raw_folder)
    if on_time_dir is None and raw_folder is not None:
        on_time_dir = raw / "on_time"
    with on_time_folder(on_time_dir) as months:
        flights = flight_pipeline(raw, on_time_dir=months)
    table = "route_quarters"
    return {table: write_table(flights, "flights", table, base_dir=base_dir)}
