"""Write the ulcc final prep tables from the ingested sources."""

from collections.abc import Iterable
from pathlib import Path

from ..output import write_table
from .db1b import load_db1b_aggregated
from .t100 import load_t100_aggregated

# The fare bounds run_ulcc applies; the package re-exports them so its test can name them.
DEFAULT_FARE_MIN = 20
DEFAULT_FARE_MAX = 5000


def run_ulcc(
    *,
    t100_folders: Iterable[str | Path],
    db1b_folders: Iterable[str | Path],
    base_dir: Path | None = None,
) -> dict[str, Path]:
    """Write every recorded period of the two ulcc tables and return their paths.

    The T-100 and DB1B files are read from ``t100_folders`` and ``db1b_folders``, and
    ``base_dir`` defaults to ``cleaned_dir()``. Nothing is downloaded. Both sources are
    prepared before any table is written, so a missing input leaves the earlier files as they
    were.
    """
    carrier_market, _ = load_t100_aggregated(
        [str(folder) for folder in t100_folders], start=None, end=None
    )
    fares, _ = load_db1b_aggregated(
        [str(folder) for folder in db1b_folders],
        start=None,
        end=None,
        fare_min=DEFAULT_FARE_MIN,
        fare_max=DEFAULT_FARE_MAX,
    )
    tables = {
        "t100_carrier_market_quarters": carrier_market,
        "db1b_market_quarters": fares,
    }
    return {
        table: write_table(frame, "ulcc", table, base_dir=base_dir)
        for table, frame in tables.items()
    }
