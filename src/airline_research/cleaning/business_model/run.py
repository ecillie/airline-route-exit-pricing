"""Write the business_model final prep tables from the ingested sources."""

from pathlib import Path

from ...util.paths import raw_dir
from ..on_time import on_time_folder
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
    on_time_dir: Path | None = None,
) -> dict[str, Path]:
    """Write the metrics and CBD distance template of every period and return the tables' paths.

    ``carrier_year_raw_metrics`` has one row for each carrier-year.
    ``airport_cbd_distance_template`` lists each carrier-year's top airports, with the distance
    left to fill in.

    The sources are read from ``t100``, ``db1b``, ``p12``, ``p6``, ``p10``, ``b43`` and
    ``custom`` under ``raw_folder``, which defaults to ``raw_dir()``, and ``base_dir`` defaults
    to ``cleaned_dir()``. On-Time is read from ``on_time_dir``, or else from ``on_time`` under a
    given ``raw_folder``. With neither, every published month is fetched from the shared volume,
    and ``ValueError`` is raised when the volume has no published month or lacks one. Only T-100
    is required: the measures of another absent source are left missing. The tables are written
    after all the preparation succeeds, so a failure while preparing leaves the earlier files as
    they were.
    """
    raw = raw_dir() if raw_folder is None else Path(raw_folder)
    if on_time_dir is None and raw_folder is not None:
        on_time_dir = raw / "on_time"
    with on_time_folder(on_time_dir) as on_time:
        metrics, template, _ = build_raw_metrics(
            t100_inputs=(raw / "t100",),
            db1b_inputs=(raw / "db1b",),
            ontime_inputs=(on_time,),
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
    tables = {
        "carrier_year_raw_metrics": metrics,
        # The template keeps the row labels of the activity it was filtered from.
        "airport_cbd_distance_template": template.reset_index(drop=True),
    }
    return {
        table: write_table(frame, "business_model", table, base_dir=base_dir)
        for table, frame in tables.items()
    }
