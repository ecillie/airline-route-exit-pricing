"""Run every robustness check, or one named check, over the model tables."""

import logging
from typing import TypedDict, Unpack, cast

from ..util.log import log_context
from ..util.paths import models_dir
from .thesis_construction import run_thesis_construction_checks
from .ulcc.domain import RobustnessCheck, RobustnessOptions
from .ulcc.record import run_and_record

_log = logging.getLogger(__name__)

# Runs only when named, over the cleaned thesis table rather than the ULCC model tables.
_THESIS = "thesis_construction"

_CHECK_NAMES = [
    *(check.value for check in RobustnessCheck if check != RobustnessCheck.ALL),
    _THESIS,
]


class RobustnessError(RuntimeError):
    """One or more checks failed; the message names each one and its cause."""


class CheckSettings(TypedDict, total=False):
    """The ``RobustnessOptions`` fields a run may set; one left out keeps its default."""

    outcomes: tuple[str, ...]
    spillover_outcomes: tuple[str, ...]
    min_event_time: int
    max_event_time: int
    reference_period: int


def _log_written(count: int) -> None:
    _log.info("%d files written", count, extra={"files": count})


def run_all(only: str | None = None, **settings: Unpack[CheckSettings]) -> dict[str, object]:
    """Run check ``only``, or every check when it is None; return the manifest of the run.

    The checks run over the tables under ``models_dir()``, with ``settings`` in place of the
    default outcomes and event window. The manifest is also printed and written beside the
    result tables, and describes this run alone. An unknown ``only`` raises ``ValueError``.

    ``thesis_construction`` runs only when named. It takes no ``settings``, writes no
    manifest and returns the written paths by name.

    A failed check does not stop the others; ``RobustnessError`` is raised once the rest
    have run, from an ``ExceptionGroup`` of the failed checks' exceptions.
    """
    if only is not None and only not in _CHECK_NAMES:
        raise ValueError(f"Unknown check {only!r}; expected one of {_CHECK_NAMES}")
    if only == _THESIS:
        if settings:
            raise ValueError(f"{_THESIS} takes no settings, got {sorted(settings)}")
        with log_context(service="robustness", service_type=_THESIS):
            try:
                paths = run_thesis_construction_checks()
            except Exception:
                _log.debug("failed", exc_info=True)
                raise
            _log_written(len(paths))
        return dict(paths)
    check = RobustnessCheck.ALL if only is None else RobustnessCheck(only)
    options = RobustnessOptions(checks=(check,), base_dir=models_dir(), **settings)
    with log_context(service="robustness", service_type=check.value):
        try:
            manifest, failure, errors = run_and_record(options)
        except Exception:
            _log.debug("failed", exc_info=True)
            raise
        # Both are filled in the order the checks ran.
        failed = cast(dict[str, str], manifest["failed_checks"])
        for name, error in zip(failed, errors, strict=True):
            with log_context(service_type=name):
                _log.debug("failed", exc_info=error)
        _log_written(len(cast(list[str], manifest["files"])))
    if failure:
        raise RobustnessError(failure) from ExceptionGroup("robustness check failures", errors)
    return manifest
