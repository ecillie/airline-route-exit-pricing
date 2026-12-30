"""Run the topic cleaners in order, or one named topic."""

import logging
from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from pathlib import Path

from ..util.log import log_context
from .business_model import run_business_model
from .raw_sources import open_raw_sources
from .route_exits import run_route_exits
from .thesis_construction import run_thesis_construction
from .ulcc import run_ulcc

_log = logging.getLogger(__name__)

# Each topic's run function, given the folder of its sources and the output folder, in the order
# they run.
_TOPICS: dict[str, Callable[[Path, Path | None], dict[str, Path]]] = {
    "route_exits": lambda raw, base_dir: run_route_exits(
        t100_folders=(raw / "t100",), marketing_folder=raw / "on_time", base_dir=base_dir
    ),
    "ulcc": lambda raw, base_dir: run_ulcc(
        t100_folders=(raw / "t100",), db1b_folders=(raw / "db1b",), base_dir=base_dir
    ),
    "business_model": lambda raw, base_dir: run_business_model(raw_folder=raw, base_dir=base_dir),
    "thesis_construction": lambda raw, base_dir: run_thesis_construction(
        raw_folder=raw, base_dir=base_dir
    ),
}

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


@contextmanager
def _topic_folders(
    names: Sequence[str], raw_folder: Path | None
) -> Generator[Callable[[str], AbstractContextManager[Path]]]:
    """Yield the function that gives the folder a topic reads its sources from.

    That is ``raw_folder`` for every topic, or without one a folder fetched from the volume.
    """
    if raw_folder is not None:
        yield lambda name: nullcontext(raw_folder)
        return
    with open_raw_sources(names) as sources:
        yield sources.topic


def run_all(
    only: str | None = None,
    *,
    raw_folder: Path | None = None,
    base_dir: Path | None = None,
) -> dict[str, dict[str, Path]]:
    """Run topic ``only``, or every topic when it is None; return the table paths by topic.

    ``thesis_construction`` runs only when named.

    The sources are read from ``raw_folder``, and the tables are written under ``base_dir``,
    which defaults to ``cleaned_dir()``. An unknown ``only`` raises ``ValueError``.

    Without a ``raw_folder``, the sources are fetched from the shared volume into a temporary
    folder. Every source the topics need is listed before any data is downloaded, and
    ``VolumeAccessError`` is raised, with no topic run, when the volume cannot be read. A topic
    whose sources are incomplete or cannot be fetched fails.

    A topic that fails does not stop the later ones; ``CleaningError`` is raised once all have
    run.
    """
    if only is not None and only not in _TOPICS:
        raise ValueError(f"Unknown topic {only!r}; expected one of {list(_TOPICS)}")
    names = [name for name in _TOPICS if name not in _NAMED_ONLY] if only is None else [only]
    written: dict[str, dict[str, Path]] = {}
    failures: dict[str, Exception] = {}
    with _topic_folders(names, raw_folder) as folder_of:
        for name in names:
            with log_context(service="cleaning", service_type=name):
                try:
                    with folder_of(name) as raw:
                        tables = _TOPICS[name](raw, base_dir)
                except Exception as exc:
                    failures[name] = exc
                    _log.debug("failed", exc_info=True)
                else:
                    written[name] = tables
                    count = len(tables)
                    _log.info("%d tables written", count, extra={"tables": count})
    if failures:
        cause = ExceptionGroup("cleaning topic failures", list(failures.values()))
        raise CleaningError(failures, written) from cause
    return written
