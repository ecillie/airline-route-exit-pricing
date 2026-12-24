"""Run every model in order, skipping the ones a failed run feeds, or one named model."""

import argparse
from collections.abc import Callable
from pathlib import Path

from .business_model import run_scoring_model
from .route_exits import run_exit_model
from .ulcc import run_ulcc_exit_model
from .ulcc.followup import run_ulcc_followup
from .ulcc.matching import run_ulcc_matching
from .ulcc.thesis_adaptation import run_ulcc_thesis_adaptation

# Each model's run function, given the cleaned folder and the models folder, in the order they run.
_RUNS: dict[str, Callable[[Path | None, Path | None], dict[str, Path]]] = {
    "route_exits": lambda cleaned, base_dir: run_exit_model(
        cleaned_base_dir=cleaned, base_dir=base_dir
    ),
    "business_model": lambda cleaned, base_dir: run_scoring_model(
        cleaned_base_dir=cleaned, base_dir=base_dir
    ),
    "ulcc_exits": lambda cleaned, base_dir: run_ulcc_exit_model(
        cleaned_base_dir=cleaned, base_dir=base_dir
    ),
    "ulcc_matching": lambda cleaned, base_dir: run_ulcc_matching(base_dir=base_dir),
    "ulcc_followup": lambda cleaned, base_dir: run_ulcc_followup(base_dir=base_dir),
    "ulcc_thesis_adaptation": lambda cleaned, base_dir: run_ulcc_thesis_adaptation(
        base_dir=base_dir
    ),
}

# The run whose output each dependent run reads.
_NEEDS = {
    "ulcc_matching": "ulcc_exits",
    "ulcc_followup": "ulcc_matching",
    "ulcc_thesis_adaptation": "ulcc_followup",
}


class ModelError(RuntimeError):
    """One or more models failed.

    ``failures`` holds each failed run's exception; ``skipped`` maps each run that never
    started to the failed or skipped run it needs; ``written`` holds the paths of the runs
    that succeeded.
    """

    def __init__(
        self,
        failures: dict[str, Exception],
        skipped: dict[str, str],
        written: dict[str, dict[str, Path]],
    ) -> None:
        self.failures = failures
        self.skipped = skipped
        self.written = written
        causes = "; ".join(f"{name} ({_describe(exc)})" for name, exc in failures.items())
        message = f"Models failed for {causes}"
        if skipped:
            message += f"; skipped {', '.join(skipped)}"
        super().__init__(message)


def _describe(error: Exception) -> str:
    """The error's type and message on one line."""
    return f"{type(error).__name__}: {' '.join(str(error).split())}"


def run_all(
    only: str | None = None,
    *,
    cleaned_base_dir: Path | None = None,
    base_dir: Path | None = None,
) -> dict[str, dict[str, Path]]:
    """Run model ``only``, or every model when it is None; return the written paths by run.

    Each model runs with its own default settings. The cleaned tables are read under
    ``cleaned_base_dir``, which defaults to ``cleaned_dir()``, and the results are read and
    written under ``base_dir``, which defaults to ``models_dir()``. An unknown ``only``
    raises ``ValueError``. A named run uses whatever earlier runs left on disk.

    A failed run does not stop the others, except that a run needing its output is skipped;
    ``ModelError`` is raised once the rest have run.
    """
    if only is not None and only not in _RUNS:
        raise ValueError(f"Unknown model {only!r}; expected one of {list(_RUNS)}")
    names = _RUNS if only is None else [only]
    written: dict[str, dict[str, Path]] = {}
    failures: dict[str, Exception] = {}
    skipped: dict[str, str] = {}
    for name in names:
        needed = _NEEDS.get(name)
        if needed in failures or needed in skipped:
            skipped[name] = needed
            print(f"{name}: skipped: needs {needed}", flush=True)
            continue
        try:
            written[name] = _RUNS[name](cleaned_base_dir, base_dir)
        except Exception as exc:
            failures[name] = exc
            print(f"{name}: failed: {_describe(exc)}", flush=True)
        else:
            print(f"{name}: {len(written[name])} files written", flush=True)
    if failures:
        cause = ExceptionGroup("model run failures", list(failures.values()))
        raise ModelError(failures, skipped, written) from cause
    return written


def main(argv: list[str] | None = None) -> None:
    """Run every model, or the one named by ``--only``, from the command line.

    A failed model exits non-zero with ``ModelError``'s message and no traceback.
    """
    parser = argparse.ArgumentParser(description="Run the models over the cleaned tables")
    parser.add_argument("--only", choices=list(_RUNS), help="run only this model")
    args = parser.parse_args(argv)
    try:
        run_all(args.only)
    except ModelError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
