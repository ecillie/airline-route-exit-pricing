"""Select official raw-source acquisition recipes through injected downloaders."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import requests


@dataclass(slots=True, frozen=True)
class FormArchiveRecipe:
    key: str
    filename: str
    monthly: bool


type DownloadDb1b = Callable[..., str]
type DownloadT100 = Callable[[requests.Session, Path, int], None]
type DownloadMarketing = Callable[[requests.Session, Path, int, int], None]
type DownloadMaster = Callable[..., str]
type DownloadForm = Callable[..., str]


@dataclass(slots=True, frozen=True)
class RawSourceDependencies:
    open_session: Callable[[], requests.Session]
    db1b: DownloadDb1b
    t100: DownloadT100
    marketing: DownloadMarketing
    master: DownloadMaster
    form: DownloadForm
    form_recipes: tuple[FormArchiveRecipe, ...]


def acquire_raw_source(
    logical_path: Path,
    destination: Path,
    dependencies: RawSourceDependencies,
) -> None:
    name = logical_path.name
    with dependencies.open_session() as session:
        session.headers["User-Agent"] = "EconResearch-ParquetGathering/1.0 (BTS public data)"
        if match := re.fullmatch(r"DB1BMarket_(\d{4})Q([1-4])\.zip", name):
            dependencies.db1b(
                session,
                destination,
                year=int(match[1]),
                quarter=int(match[2]),
                force=True,
            )
            return
        if match := re.fullmatch(r"T100_Domestic_Segment_(\d{4})\.zip", name):
            dependencies.t100(session, destination.parent, int(match[1]))
            return
        if match := re.fullmatch(r"Marketing_Carrier_On_Time_(\d{4})_(\d{1,2})\.zip", name):
            dependencies.marketing(session, destination.parent, int(match[1]), int(match[2]))
            return
        if name == "bts_master_coordinate.zip":
            dependencies.master(destination, refresh=True)
            return
        selected = next(
            (
                (recipe, match)
                for recipe in dependencies.form_recipes
                if (
                    match := re.fullmatch(
                        re.escape(recipe.filename)
                        .replace(r"\{year\}", r"(?P<year>\d{4})")
                        .replace(r"\{month\}", r"(?P<month>\d{1,2})"),
                        name,
                    )
                )
            ),
            None,
        )
        if selected is None:
            raise FileNotFoundError(f"No official download recipe for {logical_path}")
        recipe, match = selected
        dependencies.form(
            session,
            recipe.key,
            destination,
            year=int(match["year"]),
            month=int(match["month"]) if recipe.monthly else None,
            force=True,
        )
