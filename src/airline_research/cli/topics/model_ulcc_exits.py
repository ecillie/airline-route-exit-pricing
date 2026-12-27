"""Options of ``model --only ulcc_exits``, the quarterly ULCC-exit model run."""

import argparse
import logging

from ...models.ulcc import (
    DEFAULT_EXIT_RULES,
    ULCC_DEFAULT,
    ExitRules,
    run_ulcc_exit_model,
)

logger = logging.getLogger(__name__)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--ulcc",
        nargs="+",
        default=list(ULCC_DEFAULT),
        help="Two-character carrier codes treated as ULCCs (default: F9 NK G4).",
    )
    parser.add_argument("--start-quarter", help="Optional first quarter, e.g. 2019Q1.")
    parser.add_argument("--end-quarter", help="Optional last quarter, e.g. 2025Q4.")
    parser.add_argument("--min-pre-quarters", type=int, default=DEFAULT_EXIT_RULES.min_pre_quarters)
    parser.add_argument(
        "--min-post-quarters", type=int, default=DEFAULT_EXIT_RULES.min_post_quarters
    )
    parser.add_argument(
        "--min-pre-active-quarters",
        type=int,
        default=DEFAULT_EXIT_RULES.min_pre_active_quarters,
        help="Required active quarters within the pre-exit window.",
    )
    parser.add_argument(
        "--min-pre-departures",
        type=float,
        default=DEFAULT_EXIT_RULES.min_pre_departures,
        help="Minimum total departures during the pre-exit window.",
    )
    parser.add_argument(
        "--max-gap-quarters",
        type=int,
        default=DEFAULT_EXIT_RULES.max_gap_quarters,
        help="Maximum inactive quarters allowed inside the pre-exit window.",
    )
    parser.add_argument(
        "--require-other-service-quarters",
        type=int,
        default=DEFAULT_EXIT_RULES.require_other_service_quarters,
        help="Post-exit quarters in which another carrier must serve the market.",
    )


def run(args: argparse.Namespace) -> None:
    paths = run_ulcc_exit_model(
        ulcc_codes=args.ulcc,
        rules=ExitRules(
            min_pre_quarters=args.min_pre_quarters,
            min_post_quarters=args.min_post_quarters,
            min_pre_departures=args.min_pre_departures,
            min_pre_active_quarters=args.min_pre_active_quarters,
            max_gap_quarters=args.max_gap_quarters,
            require_other_service_quarters=args.require_other_service_quarters,
        ),
        start_quarter=args.start_quarter,
        end_quarter=args.end_quarter,
    )
    summary = paths["diagnostics"]
    logger.info("%s", summary.read_text(encoding="utf-8").removesuffix("\n"))
    logger.info("Wrote outputs to %s", summary.parent.resolve())
