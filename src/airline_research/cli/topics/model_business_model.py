"""Options of ``model --only business_model``, the business-model spectrum scoring."""

import argparse

from ...models.business_model import run_scoring_model


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--percentile-decimals", type=int, default=3)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Leave the overall score blank unless all 20 measures are present.",
    )


def run(args: argparse.Namespace) -> None:
    """Write the score tables and the run's settings, and no report."""
    paths = run_scoring_model(percentile_decimals=args.percentile_decimals, strict=args.strict)
    print(f"Wrote score tables to {paths['carrier_spectrum_scores'].parent.resolve()}")
