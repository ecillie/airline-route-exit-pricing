"""Options of the robustness checks, accepted only together with ``--only``."""

import argparse
from typing import cast

from ...robustness import run_all as robustness

_OPTIONS = (
    "outcomes",
    "spillover_outcomes",
    "min_event_time",
    "max_event_time",
    "reference_period",
)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    # SUPPRESS leaves an option that was not given off the namespace, so run_all's default holds.
    for name in _OPTIONS:
        many = name.endswith("outcomes")
        parser.add_argument(
            f"--{name.replace('_', '-')}",
            nargs="+" if many else None,
            type=str if many else int,
            default=argparse.SUPPRESS,
        )
    parser.set_defaults(robustness_parser=parser)


def run(args: argparse.Namespace) -> None:
    given = {
        name: tuple(value) if isinstance(value, list) else value
        for name, value in vars(args).items()
        if name in _OPTIONS
    }
    if args.only is None and given:
        flag = f"--{next(iter(given)).replace('_', '-')}"
        args.robustness_parser.error(f"{flag} needs --only with a check name")
    robustness.run_all(args.only, **cast(robustness.CheckSettings, given))
