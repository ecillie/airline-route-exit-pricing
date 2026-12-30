"""Which raw sources each cleaning topic needs, and which periods make each source complete."""

from ..ingestion.b43.download import DEFAULT_RANGE as B43_RANGE
from ..ingestion.common.periods import Kind, expand
from ..ingestion.custom.schema import PERIOD as CBD_PERIOD
from ..ingestion.db1b.download import DEFAULT_RANGE as DB1B_RANGE
from ..ingestion.on_time.download import FIRST_MONTH
from ..ingestion.p6.download import DEFAULT_RANGE as P6_RANGE
from ..ingestion.p10.download import DEFAULT_RANGE as P10_RANGE
from ..ingestion.p12.download import DEFAULT_RANGE as P12_RANGE
from ..ingestion.t100.download import DEFAULT_RANGE as T100_RANGE
from ..ingestion.thesis_construction.download import INPUTS as THESIS_PERIODS

TOPIC_SOURCES: dict[str, tuple[str, ...]] = {
    "route_exits": ("t100", "on_time"),
    "ulcc": ("t100", "db1b"),
    "business_model": ("t100", "db1b", "on_time", "p12", "p6", "p10", "b43", "custom"),
    "thesis_construction": ("db1b", "t100_mark", "gdp", "jet_fuel"),
}
# The month On-Time must reach: one that ends earlier is a backfill that has not finished.
REQUIRED_THROUGH = "2025-12"

_DEFAULT_RANGES: dict[str, tuple[Kind, tuple[str, str]]] = {
    "t100": ("year", T100_RANGE),
    "db1b": ("quarter", DB1B_RANGE),
    "p12": ("year", P12_RANGE),
    "p6": ("year", P6_RANGE),
    "p10": ("year", P10_RANGE),
    "b43": ("year", B43_RANGE),
}


class IncompleteSourceError(ValueError):
    """A source lacks a published period that a topic needs."""


def _required(source: str, published: list[str]) -> list[str]:
    """The periods a whole source must hold, through its newest published one if that is later."""
    if source == "custom":
        return [CBD_PERIOD]
    kind, (start, end) = (
        ("month", (FIRST_MONTH, REQUIRED_THROUGH))
        if source == "on_time"
        else _DEFAULT_RANGES[source]
    )
    return expand(kind, start, max([end, *published]))


def periods_to_fetch(topic: str, source: str, published: list[str]) -> list[str]:
    """The periods of ``source`` to fetch for ``topic``, sorted, out of the ``published`` ones.

    ``thesis_construction`` gets only its own periods; every other topic gets all published
    ones. ``IncompleteSourceError`` is raised when a required period is not published.
    """
    thesis = topic == "thesis_construction"
    required = THESIS_PERIODS[source] if thesis else _required(source, published)
    if missing := sorted(set(required) - set(published)):
        message = (
            f"The volume lacks {source} periods {', '.join(missing)}; "
            f"run `uv run airline-research ingest --only {source}` to publish them"
        )
        if source == "custom":
            message += (
                ". That publishes the hand-made CSV data/raw/custom/airport_cbd_distances.csv; "
                "to make the airport template for it first, run "
                "`uv run airline-research clean --only business_model --local-only`"
            )
        raise IncompleteSourceError(message)
    return sorted(required if thesis else published)
