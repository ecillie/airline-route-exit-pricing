"""Shared stage, convert and record loop for per-period source downloads."""

import tempfile
import zipfile
from collections.abc import Callable, Collection, Sequence
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import requests

from .manifest import _sha256, missing_periods, record_period
from .typed_parquet import convert_zip_member_to_parquet

CHUNK_BYTES = 1024 * 1024


def http_get_to_file(
    session: requests.Session,
    url: str,
    destination: Path,
    *,
    timeout: tuple[int, int] = (30, 1800),
) -> None:
    """Stream ``url`` to ``destination``, raising on an HTTP error status first."""
    with session.get(url, stream=True, timeout=timeout) as response:
        response.raise_for_status()
        with destination.open("wb") as handle:
            for chunk in response.iter_content(CHUNK_BYTES):
                handle.write(chunk)


def single_csv_member(zip_path: Path) -> str:
    """Return the name of the one .csv member of ``zip_path``; raise ValueError otherwise."""
    with zipfile.ZipFile(zip_path) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
    if len(names) != 1:
        raise ValueError(f"Expected one .csv member in {zip_path}, found {names}")
    return names[0]


def ingest_periods(
    target: Path,
    wanted: Sequence[str],
    *,
    schema: pa.Schema,
    fetch: Callable[[str, Path], str],
    member: Callable[[Path], str] | None = None,
    ignore_columns: Collection[str] = (),
) -> list[str]:
    """Fetch each wanted period missing from the manifest and record it; return those fetched.

    ``fetch(period, zip_path)`` downloads the period's zip to ``zip_path`` and returns the
    source URL. The entry's ``source_sha256`` is that zip's SHA-256. Each zip is staged in a
    temporary folder inside ``target`` that is removed on success and on failure; a period is
    recorded only after its conversion succeeds.
    """
    todo = missing_periods(target, wanted)
    if not todo:
        return []
    pick_member = member or single_csv_member
    target.mkdir(parents=True, exist_ok=True)
    for period in todo:
        with tempfile.TemporaryDirectory(dir=target, prefix=".stage-") as stage_name:
            stage = Path(stage_name)
            zip_path = stage / f"{period}.zip"
            url = fetch(period, zip_path)
            staged = stage / f"{period}.parquet"
            rows = convert_zip_member_to_parquet(
                zip_path,
                staged,
                schema,
                member=pick_member(zip_path),
                ignore_columns=ignore_columns,
            )
            source_sha256 = _sha256(zip_path)
            zip_path.unlink()
            record_period(
                target,
                period,
                staged,
                rows=rows,
                url=url,
                downloaded_at=datetime.now(UTC).isoformat(timespec="seconds"),
                source_sha256=source_sha256,
            )
    return todo
