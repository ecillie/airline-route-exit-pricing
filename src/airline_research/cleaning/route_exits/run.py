"""Write the route_exits final prep tables from the ingested sources."""

from collections.abc import Iterable
from pathlib import Path

from ..output import write_table
from .marketing import load_marketing_carrier_monthly_routes
from .operator import load_operator_monthly_routes

# The route_exits command imports these, so its defaults and this run cannot drift apart.
DEFAULT_SERVICE_CLASSES = ("F",)
DEFAULT_DIRECTIONAL = False
DEFAULT_MIN_ACTIVE_DEPARTURES = 1


def run_route_exits(
    *,
    t100_folders: Iterable[str | Path],
    marketing_folder: str | Path,
    base_dir: Path | None = None,
) -> dict[str, Path]:
    """Write every recorded period of the three route_exits tables and return their paths.

    T-100 is read from ``t100_folders`` and On-Time from ``marketing_folder``; ``base_dir``
    defaults to ``cleaned_dir()``. Both sources are prepared before any table is written, so a
    missing input leaves the earlier files as they were.
    """
    operator_monthly, _ = load_operator_monthly_routes(
        t100_folders,
        start=None,
        end=None,
        service_classes=DEFAULT_SERVICE_CLASSES,
        directional=DEFAULT_DIRECTIONAL,
        min_active_departures=DEFAULT_MIN_ACTIVE_DEPARTURES,
    )
    marketing_monthly, operator_detail, _ = load_marketing_carrier_monthly_routes(
        Path(marketing_folder),
        start=None,
        end=None,
        directional=DEFAULT_DIRECTIONAL,
        min_active_departures=DEFAULT_MIN_ACTIVE_DEPARTURES,
    )
    tables = {
        "operator_monthly_routes": operator_monthly,
        "marketing_monthly_routes": marketing_monthly,
        "marketing_operator_detail": operator_detail,
    }
    return {
        table: write_table(frame, "route_exits", table, base_dir=base_dir)
        for table, frame in tables.items()
    }
