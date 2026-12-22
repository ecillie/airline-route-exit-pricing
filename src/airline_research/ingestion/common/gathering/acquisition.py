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


type DownloadMaster = Callable[..., str]
type DownloadForm = Callable[..., str]


@dataclass(slots=True, frozen=True)
class RawSourceDependencies:
    open_session: Callable[[], requests.Session]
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
