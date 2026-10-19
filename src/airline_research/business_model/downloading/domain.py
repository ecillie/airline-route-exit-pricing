"""Values for business-model source collection."""

import argparse
from dataclasses import dataclass
from enum import StrEnum, auto
from pathlib import Path


class DownloadDataset(StrEnum):
    T100 = auto()
    DB1B = auto()
    ON_TIME = auto()
    P12 = auto()
    P6 = auto()
    P10 = auto()
    B43 = auto()


@dataclass(slots=True, kw_only=True, frozen=True)
class DownloadOptions:
    root: Path = Path("data/raw")
    start_year: int
    end_year: int
    datasets: tuple[DownloadDataset, ...] = tuple(DownloadDataset)
    force: bool = False


def download_options_from_namespace(args: argparse.Namespace) -> DownloadOptions:
    return DownloadOptions(
        root=args.root,
        start_year=args.start_year,
        end_year=args.end_year,
        datasets=tuple(DownloadDataset(dataset) for dataset in args.datasets),
        force=args.force,
    )
