"""Run every topic cleaner in order, or one named topic."""

import argparse
from collections.abc import Callable
from pathlib import Path

from ..util.paths import raw_dir
from .business_model import run_business_model
from .flights import run_flights
from .route_exits import run_route_exits
from .ulcc import run_ulcc

# Each topic's run function, given the raw folder and the output folder, in the order they run.
_TOPICS: dict[str, Callable[[Path, Path | None], dict[str, Path]]] = {
    "route_exits": lambda raw, base_dir: run_route_exits(
        t100_folders=(raw / "t100",), marketing_folder=raw / "on_time", base_dir=base_dir
    ),
    "ulcc": lambda raw, base_dir: run_ulcc(
        t100_folders=(raw / "t100",), db1b_folders=(raw / "db1b",), base_dir=base_dir
    ),
    "business_model": lambda raw, base_dir: run_business_model(raw_folder=raw, base_dir=base_dir),
    "flights": lambda raw, base_dir: run_flights(raw_folder=raw, base_dir=base_dir),
}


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

    The sources are read from ``raw_folder``, which defaults to ``raw_dir()``, and the tables
    are written under ``base_dir``, which defaults to ``cleaned_dir()``. An unknown ``only``
    raises ``ValueError``.

    A topic that fails does not stop the later ones; ``CleaningError`` is raised once all have
    run.
    """
    raw = raw_dir() if raw_folder is None else raw_folder
    if only is not None and only not in _TOPICS:
        raise ValueError(f"Unknown topic {only!r}; expected one of {list(_TOPICS)}")
    names = _TOPICS if only is None else [only]
    written: dict[str, dict[str, Path]] = {}
    failures: dict[str, Exception] = {}
    for name in names:
        try:
            written[name] = _TOPICS[name](raw, base_dir)
        except Exception as exc:
            failures[name] = exc
            print(f"{name}: failed: {_describe(exc)}", flush=True)
        else:
            print(f"{name}: {len(written[name])} tables written", flush=True)
    if failures:
        cause = ExceptionGroup("cleaning topic failures", list(failures.values()))
        raise CleaningError(failures, written) from cause
    return written


def main(argv: list[str] | None = None) -> None:
    """Clean every topic, or the one named by ``--only``, from the command line.

    A failed topic exits non-zero with ``CleaningError``'s message and no traceback.
    """
    parser = argparse.ArgumentParser(description="Clean the raw data into each topic's tables")
    parser.add_argument("--only", choices=list(_TOPICS), help="clean only this topic")
    args = parser.parse_args(argv)
    try:
        run_all(args.only)
    except CleaningError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
