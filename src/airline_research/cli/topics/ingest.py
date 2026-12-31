"""Options of ``ingest``: which years to download, whether to download them again, and where to.

``--start-year``, ``--end-year`` and ``--force`` are accepted only together with ``--only``. The
data also goes to the shared Databricks volume unless ``--local-only`` is given.
"""

import argparse
import os
from pathlib import Path

from databricks import sdk

from ... import storage
from ...ingestion import run_all as ingestion
from ...util.paths import VOLUME_ROOT


def _volume_files() -> storage.Files:
    """The volume's files API, after one read to show that the login works."""
    profile = os.environ.get("DATABRICKS_CONFIG_PROFILE")
    try:
        client = sdk.WorkspaceClient()
        profile = client.config.profile
        # The listing is lazy, so asking for an entry is what sends the request.
        next(iter(client.files.list_directory_contents(VOLUME_ROOT)), None)
    except Exception as error:
        raise storage.VolumeAccessError.from_error(
            error,
            profile=profile,
            not_done="nothing was downloaded",
            stay_local="--local-only skips the volume",
        ) from error
    return client.files


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--start-year", type=int, help="First year to download.")
    parser.add_argument("--end-year", type=int, help="Last year to download.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Download again what is already saved, in the volume or, with --local-only, on disk.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        help="Raw-data folder (default: data/raw). With the volume, only the airport distances "
        "CSV is read from it.",
    )
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="Keep the data in the raw-data folder, without the Databricks volume.",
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
        args.only,
        raw_folder=args.root,
        start_year=args.start_year,
        end_year=args.end_year,
        force=args.force,
        volume=None if args.local_only else _volume_files(),
    )
