"""Options of ``model --only ulcc_followup``: weighted controls and censoring of later exits."""

import argparse
import logging

from ...models.ulcc.followup import CensorMode, FollowupSettings, run_ulcc_followup

logger = logging.getLogger(__name__)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--distance-penalty", type=float, default=0.10)
    parser.add_argument("--concentration-penalty", type=float, default=0.05)
    parser.add_argument("--running-penalty", type=float, default=20.0)
    parser.add_argument("--candidate-count", type=int, default=25)
    parser.add_argument("--control-count", type=int, default=5)
    parser.add_argument("--disable-sequential-calibration", action="store_true")
    parser.add_argument("--censor-after-inactive-quarters", type=int, default=1)
    parser.add_argument(
        "--censor-mode",
        choices=list(CensorMode),
        default=CensorMode.RENORMALIZED,
    )


def run(args: argparse.Namespace) -> None:
    """Write the follow-up tables and diagnostics, and log the diagnostics."""
    settings = FollowupSettings(
        distance_penalty=args.distance_penalty,
        concentration_penalty=args.concentration_penalty,
        running_penalty=args.running_penalty,
        candidate_count=args.candidate_count,
        control_count=args.control_count,
        sequential_calibration=not args.disable_sequential_calibration,
        censor_after_inactive_quarters=args.censor_after_inactive_quarters,
        censor_mode=CensorMode(args.censor_mode),
    )
    paths = run_ulcc_followup(settings=settings)
    logger.info("%s", paths["diagnostics"].read_text(encoding="utf-8").removesuffix("\n"))
