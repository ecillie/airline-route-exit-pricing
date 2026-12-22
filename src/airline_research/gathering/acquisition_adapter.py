"""Compose existing BTS downloaders for raw gathering acquisition."""

from pathlib import Path

import requests

from .acquisition import (
    FormArchiveRecipe,
    RawSourceDependencies,
    acquire_raw_source,
)


def download_form_by_key(
    session: requests.Session,
    key: str,
    destination: Path,
    *,
    year: int,
    month: int | None,
    force: bool,
) -> str:
    from ..business_model.raw_download import download_raw_form_archive
    from ..ingestion.common.form_catalog import form_specs

    spec = next((item for item in form_specs() if item.key == key), None)
    if spec is None:
        raise KeyError(key)

    return download_raw_form_archive(
        session,
        spec,
        destination,
        year=year,
        month=month,
        force=force,
    )


def download_master_raw(destination: Path, *, refresh: bool) -> str:
    from ..airports.master_download import (
        default_master_dependencies,
        download_raw_master_coordinate,
    )
    from .cache import guard_download

    return download_raw_master_coordinate(
        destination,
        refresh=refresh,
        dependencies=default_master_dependencies(guard_download),
    )


def default_raw_source_dependencies() -> RawSourceDependencies:
    from ..business_model.raw_download import download_raw_db1b_quarter
    from ..ingestion.common.form_catalog import form_specs
    from ..route_exits.raw_download import download_raw_marketing_month
    from ..ulcc.raw_download import download_raw_t100_year

    recipes = tuple(
        FormArchiveRecipe(key=spec.key, filename=spec.filename, monthly=spec.monthly)
        for spec in form_specs()
    )
    return RawSourceDependencies(
        open_session=requests.Session,
        db1b=download_raw_db1b_quarter,
        t100=download_raw_t100_year,
        marketing=download_raw_marketing_month,
        master=download_master_raw,
        form=download_form_by_key,
        form_recipes=recipes,
    )


def acquire_default_raw_source(logical_path: Path, destination: Path) -> None:
    acquire_raw_source(logical_path, destination, default_raw_source_dependencies())
