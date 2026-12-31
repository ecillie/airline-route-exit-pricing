"""The raw sources of each cleaning topic and the airport report, fetched from the shared volume."""

import logging
import os
import shutil
import tempfile
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path

from databricks import sdk

from .. import storage
from ..ingestion.airports.download import PERIOD as AIRPORTS_PERIOD
from ..ingestion.b43.download import DEFAULT_RANGE as B43_RANGE
from ..ingestion.common import volume_sync
from ..ingestion.common.periods import Kind, expand
from ..ingestion.custom.schema import PERIOD as CBD_PERIOD
from ..ingestion.db1b.download import DEFAULT_RANGE as DB1B_RANGE
from ..ingestion.on_time.download import FIRST_MONTH
from ..ingestion.p6.download import DEFAULT_RANGE as P6_RANGE
from ..ingestion.p10.download import DEFAULT_RANGE as P10_RANGE
from ..ingestion.p12.download import DEFAULT_RANGE as P12_RANGE
from ..ingestion.t100.download import DEFAULT_RANGE as T100_RANGE
from ..ingestion.thesis_construction.download import INPUTS as THESIS_PERIODS
from ..storage import VolumeAccessError

logger = logging.getLogger(__name__)

# The cleaning topics, and ``airports`` for the airport report, which is not a cleaning topic.
TOPIC_SOURCES: dict[str, tuple[str, ...]] = {
    "route_exits": ("t100", "on_time"),
    "ulcc": ("t100", "db1b"),
    "business_model": ("t100", "db1b", "on_time", "p12", "p6", "p10", "b43", "custom"),
    "thesis_construction": ("db1b", "t100_mark", "gdp", "jet_fuel"),
    "airports": ("t100", "db1b", "airports"),
}
# The month On-Time must reach: one that ends earlier is a backfill that has not finished.
REQUIRED_THROUGH = "2025-12"

# Whether each source that is published by period comes by month, quarter or year.
PERIOD_KINDS: dict[str, Kind] = {
    "on_time": "month",
    "t100": "year",
    "t100_mark": "year",
    "db1b": "quarter",
    "p12": "year",
    "p6": "year",
    "p10": "year",
    "b43": "year",
}

# The first and the last period that ingest publishes by default.
_DEFAULT_RANGES: dict[str, tuple[str, str]] = {
    "t100": T100_RANGE,
    "db1b": DB1B_RANGE,
    "p12": P12_RANGE,
    "p6": P6_RANGE,
    "p10": P10_RANGE,
    "b43": B43_RANGE,
}


class IncompleteSourceError(ValueError):
    """A source lacks a published period that a topic needs."""


class SourceFetchError(RuntimeError):
    """A source could not be fetched from the volume."""


def _required(source: str, published: list[str]) -> list[str]:
    """The periods a whole source must hold, through its newest published one if that is later."""
    if source == "custom":
        return [CBD_PERIOD]
    if source == "airports":
        return [AIRPORTS_PERIOD]
    start, end = (FIRST_MONTH, REQUIRED_THROUGH) if source == "on_time" else _DEFAULT_RANGES[source]
    return expand(PERIOD_KINDS[source], start, max([end, *published]))


def _publish_advice(source: str, missing: list[str]) -> str:
    """How to publish the ``missing`` periods of ``source``, which are sorted.

    Without years, ingest stops at the end of the source's default range. On-Time has no such
    end: its range runs to the newest month BTS has published. With years, ingest asks for every
    quarter of them, also those BTS has not published yet: a run stops at the first of those, and
    the quarters before it are published.
    """
    command = f"uv run airline-research ingest --only {source}"
    years = stop = ""
    if source in _DEFAULT_RANGES:
        _, end = _DEFAULT_RANGES[source]
        if missing[-1] > end:
            first_year, last_year = missing[0][:4], missing[-1][:4]
            years = f" --start-year {first_year} --end-year {last_year}"
            if PERIOD_KINDS[source] == "quarter":
                stop = (
                    ". The run stops at the first quarter BTS lacks; "
                    "the quarters before it are published"
                )
    return f"run `{command}{years}` to publish them{stop}"


def periods_to_fetch(topic: str, source: str, published: list[str]) -> list[str]:
    """The periods of ``source`` to fetch for ``topic``, sorted, out of the ``published`` ones.

    ``thesis_construction`` gets only its own periods; every other topic gets all published
    ones. ``IncompleteSourceError`` is raised when a required period is not published, and a
    plain ``ValueError`` when ``TOPIC_SOURCES`` does not give ``topic`` that ``source``.
    """
    if source not in TOPIC_SOURCES.get(topic, ()):
        raise ValueError(f"Topic {topic!r} is unknown or does not read the source {source!r}")
    thesis = topic == "thesis_construction"
    required = THESIS_PERIODS[source] if thesis else _required(source, published)
    if missing := sorted(set(required) - set(published)):
        message = (
            f"The volume lacks {source} periods {', '.join(missing)}; "
            f"{_publish_advice(source, missing)}"
        )
        if source == "custom":
            message += (
                ". That publishes the hand-made CSV data/raw/custom/airport_cbd_distances.csv; "
                "to make the airport template for it first, run "
                "`uv run airline-research clean --only business_model --local-only`"
            )
        raise IncompleteSourceError(message)
    return sorted(required if thesis else published)


class RawSources:
    """The raw sources of one run, each fetched when first needed and deleted after its last use."""

    def __init__(
        self,
        files: storage.Files,
        root: Path,
        topics: Sequence[str],
        published: dict[str, list[str]],
    ) -> None:
        self._files = files
        self._root = root
        self._topics = tuple(topics)
        self._periods: dict[str, set[str]] = {}
        self._incomplete: dict[str, IncompleteSourceError] = {}
        self._fetched: set[str] = set()
        self._failed: dict[str, Exception] = {}
        for topic in self._topics:
            try:
                wanted = {
                    source: periods_to_fetch(topic, source, published[source])
                    for source in TOPIC_SOURCES[topic]
                }
            except IncompleteSourceError as error:
                self._incomplete[topic] = error
                continue
            for source, periods in wanted.items():
                self._periods.setdefault(source, set()).update(periods)

    @contextmanager
    def topic(self, name: str) -> Generator[Path]:
        """Yield a folder that holds one folder per source that the topic ``name`` needs.

        ``IncompleteSourceError`` is raised when the volume lacks a period that the topic needs,
        and ``SourceFetchError`` when one of its sources cannot be fetched. When the block ends,
        or on either error, the sources that no later topic needs are deleted.
        """
        try:
            if name in self._incomplete:
                raise self._incomplete[name]
            for source in TOPIC_SOURCES[name]:
                self._check_not_failed(source)
            for source in TOPIC_SOURCES[name]:
                self._fetch(source)
            yield self._root
        finally:
            self._delete_after(name)

    def _check_not_failed(self, source: str) -> None:
        if error := self._failed.get(source):
            raise SourceFetchError(f"Cannot fetch {source} from the volume: {error}") from error

    def _fetch(self, source: str) -> None:
        if source in self._fetched:
            return
        logger.info("Fetching %s from the volume", source)
        try:
            volume_sync.restore(
                self._files, source, self._root / source, periods=self._periods[source]
            )
        except Exception as error:
            self._failed[source] = error
            self._delete(source)
            self._check_not_failed(source)
        self._fetched.add(source)

    def _delete_after(self, name: str) -> None:
        later = self._topics[self._topics.index(name) + 1 :]
        needed = {source for topic in later for source in TOPIC_SOURCES[topic]}
        for source in TOPIC_SOURCES[name]:
            if source not in needed:
                self._delete(source)

    def _delete(self, source: str) -> None:
        self._fetched.discard(source)
        folder = self._root / source
        if folder.exists():
            shutil.rmtree(folder)
            logger.info("Deleted the fetched %s files", source)


def _list_published(
    sources: Sequence[str], files: storage.Files | None, *, stay_local: str | None
) -> tuple[storage.Files, dict[str, list[str]]]:
    """The volume's files API and each source's published periods, which show the login works."""
    profile = os.environ.get("DATABRICKS_CONFIG_PROFILE")
    try:
        if files is None:
            client = sdk.WorkspaceClient()
            profile = client.config.profile
            files = client.files
        published = {source: storage.published_periods(files, source) for source in sources}
    except Exception as error:
        raise VolumeAccessError.from_error(
            error,
            profile=profile,
            not_done="no raw data was fetched",
            stay_local=stay_local,
        ) from error
    return files, published


@contextmanager
def open_raw_sources(
    topics: Sequence[str], *, files: storage.Files | None = None
) -> Generator[RawSources]:
    """Yield the raw sources of ``topics``, to be entered one topic at a time in the given order.

    Every source the topics need is listed here, before any data is downloaded; ``files`` is the
    volume's files API, by default that of a new ``WorkspaceClient``. ``VolumeAccessError`` is
    raised when the volume cannot be read; its message says how to use local files instead, except
    for ``airports``, whose report reads only the volume. The fetched files are kept in a
    temporary folder that is removed when the block ends.
    """
    sources = list(dict.fromkeys(source for topic in topics for source in TOPIC_SOURCES[topic]))
    stay_local = (
        None
        if "airports" in topics
        else "to use local files instead, run `clean --local-only` or give a raw folder"
    )
    files, published = _list_published(sources, files, stay_local=stay_local)
    with tempfile.TemporaryDirectory(prefix="raw-") as temporary:
        yield RawSources(files, Path(temporary), topics, published)
