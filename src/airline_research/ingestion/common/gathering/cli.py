"""Import or download BTS records into the repository's Parquet-first cache."""

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from . import cache
from .domain import gathering_options_from_namespace
from .policy import GatheringRequestPolicy
from .use_cases import GatheringDependencies, run_gathering_command


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "inputs",
        nargs="*",
        type=Path,
        help=(
            "Repository source ZIP paths or source directories; "
            "defaults to the current source inventory."
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Download a fresh source even if Parquet is present.",
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--storage-report",
        action="store_true",
        help=(
            "Report sources, reader views, staging, and protected storage separately; no gathering."
        ),
    )
    actions.add_argument(
        "--maintain",
        action="store_true",
        help="Plan removal of rebuildable views and abandoned staging; never source generations.",
    )
    actions.add_argument(
        "--recover",
        metavar="GENERATION",
        help="Select a verified retained generation for exactly one source ZIP path.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify every source checksum in the storage report, offline.",
    )
    parser.add_argument(
        "--view-budget-mib",
        type=int,
        help=(
            "Set the persistent reader-view budget with --maintain (default 256 MiB). "
            "Zero disables persistence."
        ),
    )
    parser.add_argument(
        "--clear-views",
        action="store_true",
        help="Evict all rebuildable reader views with --maintain.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply a maintenance plan; without this flag maintenance is read-only.",
    )
    return parser


def display_storage_result(value: dict) -> None:
    print(json.dumps(value, indent=2))


def display_gather_progress(index: int, total: int, source: Path) -> None:
    print(
        f"[{index}/{total}] Gathering {source.relative_to(cache.default_gathering_paths().root)}",
        flush=True,
    )


def display_source_result(generation: Path, manifest: dict) -> None:
    print(
        json.dumps(
            {
                "source": manifest["source_path"],
                "rows": sum(member["rows"] for member in manifest["members"]),
                "parquet_bytes": sum(member["bytes"] for member in manifest["members"]),
                "generation": str(generation.relative_to(cache.default_gathering_paths().root)),
            }
        ),
        flush=True,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    options = gathering_options_from_namespace(parser.parse_args(argv))
    if violation := GatheringRequestPolicy(options=options).find_violation():
        parser.error(str(violation))
    from . import storage

    dependencies = GatheringDependencies(
        root=cache.default_gathering_paths().root,
        registered=cache.registered,
        ensure=cache.ensure,
        report=storage.report,
        maintain=storage.maintain,
        recover=storage.recover,
        display_storage=display_storage_result,
        display_progress=display_gather_progress,
        display_source=display_source_result,
    )
    if violation := run_gathering_command(options, dependencies):
        parser.error(str(violation))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
