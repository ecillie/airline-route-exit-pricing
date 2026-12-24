"""Run every robustness check, or one named check, over the model tables."""

import argparse
from typing import TypedDict, Unpack

from ..util.paths import models_dir
from .ulcc.domain import RobustnessCheck, RobustnessOptions
from .ulcc.record import run_and_record

_CHECK_NAMES = [check.value for check in RobustnessCheck if check != RobustnessCheck.ALL]


class RobustnessError(RuntimeError):
    """One or more checks failed; the message names each one and its cause."""


class CheckSettings(TypedDict, total=False):
    """The ``RobustnessOptions`` fields a run may set; one left out keeps its default."""

    outcomes: tuple[str, ...]
    spillover_outcomes: tuple[str, ...]
    min_event_time: int
    max_event_time: int
    reference_period: int


def run_all(only: str | None = None, **settings: Unpack[CheckSettings]) -> dict[str, object]:
    """Run check ``only``, or every check when it is None; return the manifest of the run.

    The checks run over the tables under ``models_dir()``, with ``settings`` in place of the
    default outcomes and event window. The manifest is also printed and written beside the
    result tables, and describes this run alone. An unknown ``only`` raises ``ValueError``.

    A failed check does not stop the others; ``RobustnessError`` is raised once the rest
    have run, from an ``ExceptionGroup`` of the failed checks' exceptions.
    """
    if only is not None and only not in _CHECK_NAMES:
        raise ValueError(f"Unknown check {only!r}; expected one of {_CHECK_NAMES}")
    check = RobustnessCheck.ALL if only is None else RobustnessCheck(only)
    options = RobustnessOptions(checks=(check,), base_dir=models_dir(), **settings)
    manifest, failure, errors = run_and_record(options)
    if failure:
        raise RobustnessError(failure) from ExceptionGroup("robustness check failures", errors)
    return manifest


def main(argv: list[str] | None = None) -> None:
    """Run every check, or the one named by ``--only``, from the command line.

    A failed check exits non-zero with ``RobustnessError``'s message and no traceback.
    """
    parser = argparse.ArgumentParser(description="Run the robustness checks over the model tables")
    parser.add_argument("--only", choices=_CHECK_NAMES, help="run only this check")
    args = parser.parse_args(argv)
    try:
        run_all(args.only)
    except RobustnessError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
