"""Redraw every report from the saved tables, or one named report, without running a model.

The airport locations report reads raw data and is built only when named.
"""

import argparse
from collections.abc import Callable
from pathlib import Path

from ..airports.domain import AirportLocationOptions
from ..util.paths import outputs_dir
from .airports import write_airport_reports
from .robustness_figures import redraw_robustness_figures
from .route_exits.rebuild import rebuild_route_exit_reports
from .scoring import OUTPUT_FOLDER, write_scoring_reports


def _route_exits(cleaned: Path | None, models: Path | None, output: Path) -> tuple[Path, ...]:
    return rebuild_route_exit_reports(models_base_dir=models, output_dir=output)


def _scoring(cleaned: Path | None, models: Path | None, output: Path) -> tuple[Path, ...]:
    return write_scoring_reports(
        output / OUTPUT_FOLDER, cleaned_base_dir=cleaned, models_base_dir=models
    )


def _robustness_figures(
    cleaned: Path | None, models: Path | None, output: Path
) -> tuple[Path, ...]:
    figures = redraw_robustness_figures(
        models_base_dir=models, figures_dir=output / "ulcc" / "robustness_checks"
    )
    for table in figures.skipped:
        print(f"robustness_figures: skipped {table}: not saved", flush=True)
    return figures.written


def _airports(cleaned: Path | None, models: Path | None, output: Path) -> tuple[Path, ...]:
    defaults = AirportLocationOptions()
    return write_airport_reports(
        AirportLocationOptions(
            output=output / defaults.output.name,
            diagnostics=output / defaults.diagnostics.name,
        )
    )


# Each report's build function, given the cleaned, models and output folders.
_REPORTS: dict[str, Callable[[Path | None, Path | None, Path], tuple[Path, ...]]] = {
    "route_exits": _route_exits,
    "scoring": _scoring,
    "robustness_figures": _robustness_figures,
    "airports": _airports,
}

# Reports left out when no report is named.
_NAMED_ONLY = frozenset({"airports"})


class ReportError(RuntimeError):
    """One or more reports could not be built.

    ``failures`` holds each failed report's exception; ``written`` holds the paths of the
    reports that succeeded.
    """

    def __init__(
        self, failures: dict[str, Exception], written: dict[str, tuple[Path, ...]]
    ) -> None:
        self.failures = failures
        self.written = written
        causes = "; ".join(f"{name} ({_describe(exc)})" for name, exc in failures.items())
        super().__init__(f"Reports failed for {causes}")


def _describe(error: Exception) -> str:
    """The error's type and message on one line."""
    return f"{type(error).__name__}: {' '.join(str(error).split())}"


def run_all(
    only: str | None = None,
    *,
    cleaned_base_dir: Path | None = None,
    models_base_dir: Path | None = None,
    output_dir: Path | None = None,
) -> dict[str, tuple[Path, ...]]:
    """Build report ``only``, or every report but ``airports`` when it is None.

    Returns the written paths by report.

    The cleaned tables are read under ``cleaned_base_dir``, which defaults to
    ``cleaned_dir()``, the model tables under ``models_base_dir``, which defaults to
    ``models_dir()``, and the reports are written under ``output_dir``, which defaults to
    ``outputs_dir()``. An unknown ``only`` raises ``ValueError``.

    A figure table that is not saved is listed as skipped and is not a failure. A failed
    report does not stop the others; ``ReportError`` is raised once the rest have been built.
    """
    if only is not None and only not in _REPORTS:
        raise ValueError(f"Unknown report {only!r}; expected one of {list(_REPORTS)}")
    names = [name for name in _REPORTS if name not in _NAMED_ONLY] if only is None else [only]
    output = outputs_dir() if output_dir is None else output_dir
    written: dict[str, tuple[Path, ...]] = {}
    failures: dict[str, Exception] = {}
    for name in names:
        try:
            written[name] = _REPORTS[name](cleaned_base_dir, models_base_dir, output)
        except Exception as exc:
            failures[name] = exc
        else:
            print(f"{name}: {len(written[name])} files written", flush=True)
    if failures:
        cause = ExceptionGroup("report failures", list(failures.values()))
        raise ReportError(failures, written) from cause
    return written


def main(argv: list[str] | None = None) -> None:
    """Build every report but ``airports``, or the one named by ``--only``, from the command line.

    A failed report exits non-zero with ``ReportError``'s message and no traceback.
    """
    parser = argparse.ArgumentParser(description="Redraw the reports from the saved tables")
    parser.add_argument("--only", choices=list(_REPORTS), help="build only this report")
    args = parser.parse_args(argv)
    try:
        run_all(args.only)
    except ReportError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
