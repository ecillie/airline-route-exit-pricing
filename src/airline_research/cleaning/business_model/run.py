"""Write the business_model final prep table from the ingested sources."""

from pathlib import Path

from ...util.paths import raw_dir
from ..output import write_table
from .metrics import build_raw_metrics

# The business_model command imports these, so its defaults and this run cannot drift apart.
DEFAULT_MIN_DEPARTURES = 1_000
DEFAULT_MIN_DB1B_QUARTERS = 4
DEFAULT_MIN_ONTIME_MONTHS = 12
DEFAULT_ON_TIME_CARRIER_BASIS = "operating"


def run_business_model(
    *,
    raw_folder: str | Path | None = None,
    base_dir: Path | None = None,
) -> dict[str, Path]:
    """Write the carrier-year raw metrics of every recorded period and return the table's path.

    The sources are read from ``t100``, ``db1b``, ``on_time``, ``p12``, ``p6``, ``p10``,
    ``b43`` and ``custom`` under ``raw_folder``, which defaults to ``raw_dir()``, and
    ``base_dir`` defaults to ``cleaned_dir()``. Nothing is downloaded. Only T-100 is required:
    the measures of another absent folder are left missing. The table is written after all the
    preparation succeeds, so a failure leaves the earlier file as it was.
    """
    raw = raw_dir() if raw_folder is None else Path(raw_folder)
    metrics, _, _ = build_raw_metrics(
        t100_inputs=(raw / "t100",),
        db1b_inputs=(raw / "db1b",),
        ontime_inputs=(raw / "on_time",),
        p12_inputs=(raw / "p12",),
        p6_inputs=(raw / "p6",),
        p10_inputs=(raw / "p10",),
        b43_inputs=(raw / "b43",),
        cbd_folder=raw / "custom",
        min_departures=DEFAULT_MIN_DEPARTURES,
        min_db1b_quarters=DEFAULT_MIN_DB1B_QUARTERS,
        min_ontime_months=DEFAULT_MIN_ONTIME_MONTHS,
        ontime_carrier_basis=DEFAULT_ON_TIME_CARRIER_BASIS,
    )
    table = "carrier_year_raw_metrics"
    return {table: write_table(metrics, "business_model", table, base_dir=base_dir)}
