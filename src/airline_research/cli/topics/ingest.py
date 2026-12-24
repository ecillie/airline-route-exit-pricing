"""Options of ``ingest``: which years to download, and whether to download them again.

They are accepted only together with ``--only``.
"""

import argparse

from ...ingestion import run_all as ingestion


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--start-year", type=int, help="First year to download.")
    parser.add_argument("--end-year", type=int, help="Last year to download.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Download again what is already on disk.",
    )
    parser.set_defaults(ingest_parser=parser)


def run(args: argparse.Namespace) -> None:
    given = [
        flag
        for flag, used in (
            ("--start-year", args.start_year is not None),
            ("--end-year", args.end_year is not None),
            ("--force", args.force),
        )
        if used
    ]
    if args.only is None and given:
        args.ingest_parser.error(f"{given[0]} needs --only with a source name")
    ingestion.run_all(
        args.only, start_year=args.start_year, end_year=args.end_year, force=args.force
    )
