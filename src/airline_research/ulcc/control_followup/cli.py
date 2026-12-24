"""Run the prospective weighted-control and censoring sensitivity."""

import argparse
from collections.abc import Sequence

from ...models.ulcc.followup import CensorMode, FollowupSettings, run_ulcc_followup


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Select pre-exit weighted ULCC controls and censor later exits."
    )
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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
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
    try:
        paths = run_ulcc_followup(settings=settings)
    except (FileNotFoundError, ValueError) as error:
        parser.error(str(error))
    print(paths["diagnostics"].read_text(encoding="utf-8"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
