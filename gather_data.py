#!/usr/bin/env python3
"""Import or download BTS records into the repository's Parquet-first cache."""

import argparse
from collections.abc import Sequence
from pathlib import Path

from airline_research.ingestion.common.gathering import cli
from airline_research.ingestion.common.gathering.cache import ROOT as ROOT
from airline_research.ingestion.common.gathering.cache import ensure as ensure
from airline_research.ingestion.common.gathering.cache import registered as registered
from airline_research.ingestion.common.gathering.domain import (
    gathering_options_from_namespace as gathering_options_from_namespace,
)
from airline_research.ingestion.common.gathering.policy import (
    GatheringRequestPolicy as GatheringRequestPolicy,
)
from airline_research.ingestion.common.gathering.use_cases import (
    GatheringDependencies as GatheringDependencies,
)
from airline_research.ingestion.common.gathering.use_cases import (
    run_gathering_command as run_gathering_command,
)


def build_parser() -> argparse.ArgumentParser:
    return cli.build_parser()


def display_storage_result(value: dict) -> None:
    cli.display_storage_result(value)


def display_gather_progress(index: int, total: int, source: Path) -> None:
    cli.display_gather_progress(index, total, source)


def display_source_result(generation: Path, manifest: dict) -> None:
    cli.display_source_result(generation, manifest)


def main(argv: Sequence[str] | None = None):
    return cli.main(argv)


def run_gathering_cli(argv: Sequence[str] | None = None) -> int:
    return cli.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
