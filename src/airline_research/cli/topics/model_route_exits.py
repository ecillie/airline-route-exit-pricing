"""Options of ``model --only route_exits``: the exit rules of one carrier level."""

import argparse
import logging

from ...models.route_exits import run_exit_model

logger = logging.getLogger(__name__)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--carrier-level",
        choices=("marketing", "operator"),
        default="marketing",
        help=("Define exits for the branded marketing carrier (default) or the physical operator."),
    )
    parser.add_argument(
        "--min-absence-months",
        type=int,
        default=12,
        help="Consecutive inactive months required for an exit (default: 12).",
    )
    parser.add_argument(
        "--min-active-months-before-exit",
        type=int,
        default=12,
        help="Active months required in the 12 months before exit (default: 12).",
    )
    parser.add_argument(
        "--min-performed-flights-before-exit",
        type=float,
        default=10,
        help="Minimum performed flights during the 12 months before exit.",
    )
    parser.add_argument(
        "--require-competing-airline-at-exit",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Require another airline on the exact route in the exit-start month.",
    )


def run(args: argparse.Namespace) -> None:
    """Write the exit events and the run's settings, and no report."""
    (path,) = run_exit_model(
        carrier_level=args.carrier_level,
        min_absence_months=args.min_absence_months,
        min_active_months_before_exit=args.min_active_months_before_exit,
        min_performed_flights_before_exit=args.min_performed_flights_before_exit,
        require_competing_airline_at_exit=args.require_competing_airline_at_exit,
    ).values()
    logger.info("Wrote exit events to %s", path.resolve())
