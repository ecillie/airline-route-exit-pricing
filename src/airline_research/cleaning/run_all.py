"""Run the topic cleaners in order, or one named topic."""

import logging
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

from ..util.log import log_context
from ..util.paths import raw_dir
from .business_model import run_business_model
from .flights import run_flights
from .on_time import on_time_folder
from .route_exits import run_route_exits
from .thesis_construction import run_thesis_construction
from .ulcc import run_ulcc

_log = logging.getLogger(__name__)

# Each topic's run function, given the raw folder, the On-Time folder and the output folder, in the
# order they run. The On-Time folder is None only for the topics outside _ON_TIME_TOPICS.
_TOPICS: dict[str, Callable[[Path, Path | None, Path | None], dict[str, Path]]] = {
    "route_exits": lambda raw, on_time, base_dir: run_route_exits(
        t100_folders=(raw / "t100",), marketing_folder=on_time, base_dir=base_dir
    ),
    "ulcc": lambda raw, on_time, base_dir: run_ulcc(
        t100_folders=(raw / "t100",), db1b_folders=(raw / "db1b",), base_dir=base_dir
    ),
    "business_model": lambda raw, on_time, base_dir: run_business_model(
        raw_folder=raw, on_time_dir=on_time, base_dir=base_dir
    ),
    "flights": lambda raw, on_time, base_dir: run_flights(
        raw_folder=raw, on_time_dir=on_time, base_dir=base_dir
    ),
    "thesis_construction": lambda raw, on_time, base_dir: run_thesis_construction(
        raw_folder=raw, base_dir=base_dir
    ),
}

_ON_TIME_TOPICS = frozenset({"route_exits", "business_model", "flights"})

# Topics run only when named, so a run of every topic leaves them out.
_NAMED_ONLY = frozenset({"thesis_construction"})


class CleaningError(RuntimeError):
    """One or more topics failed.

    ``failures`` holds each failed topic's exception; ``written`` holds the table paths of the
    topics that succeeded.
    """

    def __init__(self, failures: dict[str, Exception], written: dict[str, dict[str, Path]]) -> None:
        self.failures = failures
        self.written = written
        causes = "; ".join(f"{name} ({_describe(exc)})" for name, exc in failures.items())
        super().__init__(f"Cleaning failed for {causes}")


def _describe(error: Exception) -> str:
    """The error's type and message on one line."""
    return f"{type(error).__name__}: {' '.join(str(error).split())}"


def run_all(
    only: str | None = None,
    *,
    raw_folder: Path | None = None,
    base_dir: Path | None = None,
) -> dict[str, dict[str, Path]]:
    """Run topic ``only``, or every topic when it is None; return the table paths by topic.

    ``thesis_construction`` runs only when named.

    The sources are read from ``raw_folder``, which defaults to ``raw_dir()``, and the tables
    are written under ``base_dir``, which defaults to ``cleaned_dir()``. An unknown ``only``
    raises ``ValueError``.

    On-Time is read from ``on_time`` under a given ``raw_folder``. Without one, the published
    months are fetched from the shared volume once, into a temporary folder that the topics
    reading On-Time share; if that fails, each of those topics fails.

    A topic that fails does not stop the later ones; ``CleaningError`` is raised once all have
    run.
    """
    raw = raw_dir() if raw_folder is None else raw_folder
    if only is not None and only not in _TOPICS:
        raise ValueError(f"Unknown topic {only!r}; expected one of {list(_TOPICS)}")
    names = [name for name in _TOPICS if name not in _NAMED_ONLY] if only is None else [only]
    written: dict[str, dict[str, Path]] = {}
    failures: dict[str, Exception] = {}
    with ExitStack() as cleanup:
        on_time: Path | None = None
        unavailable: Exception | None = None
        if _ON_TIME_TOPICS.intersection(names):
            given = None if raw_folder is None else raw_folder / "on_time"
            try:
                on_time = cleanup.enter_context(on_time_folder(given))
            except Exception as exc:
                unavailable = exc
        for name in names:
            with log_context(service="cleaning", service_type=name):
                try:
                    if unavailable is not None and name in _ON_TIME_TOPICS:
                        raise unavailable
                    written[name] = _TOPICS[name](raw, on_time, base_dir)
                except Exception as exc:
                    failures[name] = exc
                    _log.debug("failed", exc_info=True)
                else:
                    count = len(written[name])
                    _log.info("%d tables written", count, extra={"tables": count})
    if failures:
        cause = ExceptionGroup("cleaning topic failures", list(failures.values()))
        raise CleaningError(failures, written) from cause
    return written
