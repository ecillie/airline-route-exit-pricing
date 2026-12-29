"""Options for ``model --only ulcc_matching``: risk-set control matching."""

import argparse
import logging

from ...models.ulcc.matching import run_ulcc_matching
from ...ulcc.matching.domain import matching_options_from_namespace

logger = logging.getLogger(__name__)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--controls-per-treated", type=int, default=1)
    parser.add_argument(
        "--pre-event-quarters",
        "--pre-periods",
        dest="pre_event_quarters",
        type=int,
        default=4,
        help="Consecutive quarters before event quarter (default: 4).",
    )
    parser.add_argument(
        "--post-event-quarters",
        "--post-periods",
        dest="post_event_quarters",
        type=int,
        default=4,
        help="Consecutive quarters after event quarter (default: 4).",
    )
    parser.add_argument(
        "--max-distance",
        type=float,
        help="Optional standardized-distance caliper; omitted by default.",
    )
    parser.add_argument(
        "--balance-tolerance",
        type=float,
        help=(
            "Maximum absolute standardized mean difference imposed during "
            "global one-to-one matching (default: 0.05). Applies only with "
            "--no-prospective-controls."
        ),
    )
    parser.add_argument(
        "--disable-global-balance",
        action="store_true",
        help=(
            "Use independent nearest matches without aggregate constraints. "
            "Applies only with --no-prospective-controls."
        ),
    )
    parser.add_argument(
        "--max-control-reuse",
        type=int,
        help=(
            "Maximum events assigned the same control market (default: 1). "
            "Applies only with --no-prospective-controls."
        ),
    )
    parser.add_argument(
        "--allow-unlimited-control-reuse",
        action="store_true",
        help=(
            "Do not constrain reuse of a control market across events. "
            "Applies only with --no-prospective-controls."
        ),
    )
    parser.add_argument(
        "--prospective-controls",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "Select controls from pre-exit information without future-service filters "
            "(default: on). Prospective matching applies no global balance or reuse cap."
        ),
    )
    parser.add_argument(
        "--require-full-sample-presence",
        action="store_true",
        help="Require the exiting ULCC active on a control in every sample quarter.",
    )
    parser.add_argument("--min-pre-quarters", type=int, default=4)
    parser.add_argument("--min-post-quarters", type=int, default=5)
    parser.add_argument("--min-pre-active-quarters", type=int, default=4)
    parser.add_argument("--min-pre-departures", type=float, default=12)
    parser.add_argument("--max-gap-quarters", type=int, default=0)
    parser.add_argument("--require-other-service-quarters", type=int, default=5)


def run(args: argparse.Namespace) -> None:
    """Match controls for the saved ULCC exits, then log the diagnostics.

    A flag that only global balance matching reads raises ``ValueError`` unless
    ``--no-prospective-controls`` is given.
    """
    if args.prospective_controls:
        for flag, value in (
            ("--balance-tolerance", args.balance_tolerance),
            ("--max-control-reuse", args.max_control_reuse),
        ):
            if value is not None:
                raise ValueError(f"{flag} applies only with --no-prospective-controls")
    options = matching_options_from_namespace(args)
    paths = run_ulcc_matching(rules=options.exit_rules, settings=options.match_settings)
    logger.info("%s", paths["diagnostics"].read_text(encoding="utf-8").removesuffix("\n"))
    logger.info("Wrote control-matching outputs to %s", paths["diagnostics"].parent.resolve())
