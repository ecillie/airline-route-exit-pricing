"""Options of ``clean``: the cleaning topics, and saving a flight or fare source's tables.

``--only`` with a source name saves that source's cleaned periods in Databricks, and ``--force``
is accepted only then. Without a source name the topics are cleaned.
"""

import argparse

from ...cleaning import run_all as cleaning
from ...cleaning import save_sources
from ...cleaning.source_tables import SOURCES


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--force",
        action="store_true",
        help="Save again the periods of a source whose raw data is unchanged.",
    )
    parser.set_defaults(clean_parser=parser)


def run(args: argparse.Namespace) -> None:
    if args.only in SOURCES:
        if args.local_only:
            args.clean_parser.error(
                f"--local-only cannot be used with --only {args.only}: "
                "these tables are saved only in Databricks"
            )
        save_sources.save_source(args.only, force=args.force)
        return
    if args.force:
        args.clean_parser.error("--force needs --only with a source name")
    if args.local_only:
        cleaning.run_all(args.only, raw_folder=args.raw_folder)
    else:
        cleaning.run_all(args.only)
