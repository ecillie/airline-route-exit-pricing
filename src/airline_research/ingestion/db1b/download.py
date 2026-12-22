"""Download DB1B Market quarters and keep each as one typed Parquet file."""

import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import requests

from ...util.paths import raw_dir
from ..common.manifest import missing_periods, record_period
from ..common.periods import resolve
from ..common.typed_parquet import convert_zip_member_to_parquet
from .schema import DB1B_SCHEMA

URL = (
    "https://transtats.bts.gov/PREZIP/Origin_and_Destination_Survey_DB1BMarket_{year}_{quarter}.zip"
)
DEFAULT_RANGE = ("2021Q1", "2025Q2")
TIMEOUT = (30, 1800)
CHUNK_BYTES = 1024 * 1024


def _fetch_zip(session: requests.Session, url: str, destination: Path) -> None:
    with session.get(url, stream=True, timeout=TIMEOUT) as response:
        response.raise_for_status()
        with destination.open("wb") as handle:
            for chunk in response.iter_content(CHUNK_BYTES):
                handle.write(chunk)


def _csv_member(zip_path: Path) -> str:
    with zipfile.ZipFile(zip_path) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
    if len(names) != 1:
        raise ValueError(f"Expected one .csv member in {zip_path}, found {names}")
    return names[0]


def download_db1b(
    folder: Path | None = None,
    *,
    start: str | None = None,
    end: str | None = None,
    session: requests.Session | None = None,
) -> list[str]:
    """Fetch each wanted quarter missing from the manifest; return the periods fetched."""
    target = folder if folder is not None else raw_dir() / "db1b"
    override = (
        None
        if start is None and end is None
        else (start or DEFAULT_RANGE[0], end or DEFAULT_RANGE[1])
    )
    wanted = resolve("quarter", DEFAULT_RANGE, override)
    todo = missing_periods(target, wanted)
    if not todo:
        return []
    http = session or requests.Session()
    target.mkdir(parents=True, exist_ok=True)
    for period in todo:
        year, quarter = period.split("Q")
        url = URL.format(year=year, quarter=quarter)
        with tempfile.TemporaryDirectory(dir=target, prefix=".stage-") as stage_name:
            stage = Path(stage_name)
            zip_path = stage / f"{period}.zip"
            _fetch_zip(http, url, zip_path)
            staged = stage / f"{period}.parquet"
            rows = convert_zip_member_to_parquet(
                zip_path,
                staged,
                DB1B_SCHEMA,
                member=_csv_member(zip_path),
                ignore_columns=("",),
            )
            zip_path.unlink()
            record_period(
                target,
                period,
                staged,
                rows=rows,
                url=url,
                downloaded_at=datetime.now(UTC).isoformat(timespec="seconds"),
            )
    return todo
