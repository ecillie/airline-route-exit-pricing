"""Per-source manifest of downloaded period Parquet files."""

import hashlib
import json
import os
import shutil
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

MANIFEST_NAME = "manifest.json"


@dataclass(frozen=True)
class PeriodRecord:
    period: str
    file: str
    rows: int
    sha256: str
    url: str
    downloaded_at: str
    source_sha256: str = ""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_manifest(folder: Path) -> dict[str, PeriodRecord]:
    """Return the manifest entries by period; empty when the folder has no manifest."""
    path = folder / MANIFEST_NAME
    if not path.exists():
        return {}
    periods = json.loads(path.read_text())["periods"]
    return {period: PeriodRecord(period=period, **entry) for period, entry in periods.items()}


def _write_manifest(folder: Path, records: dict[str, PeriodRecord]) -> None:
    path = folder / MANIFEST_NAME
    temp = path.with_name(f".{path.name}.tmp")
    payload = {
        "periods": {
            period: {k: v for k, v in asdict(record).items() if k != "period"}
            for period, record in records.items()
        }
    }
    try:
        temp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def record_period(
    folder: Path,
    period: str,
    staged: Path,
    *,
    rows: int,
    url: str,
    downloaded_at: str,
    source_sha256: str = "",
) -> PeriodRecord:
    """Move ``staged`` into ``folder`` and add its manifest entry as one step.

    When the manifest write fails the previous period file, if any, is restored and the previous
    manifest is kept.
    """
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / f"{period}.parquet"
    record = PeriodRecord(
        period=period,
        file=final.name,
        rows=rows,
        sha256=_sha256(staged),
        url=url,
        downloaded_at=downloaded_at,
        source_sha256=source_sha256,
    )
    records = read_manifest(folder)
    records[period] = record
    set_aside = final.with_name(f".{final.name}.previous")
    set_aside.unlink(missing_ok=True)
    if final.exists():
        os.replace(final, set_aside)
    try:
        shutil.move(staged, final)
        _write_manifest(folder, records)
    except BaseException:
        final.unlink(missing_ok=True)
        if set_aside.exists():
            os.replace(set_aside, final)
        raise
    set_aside.unlink(missing_ok=True)
    return record


def missing_periods(folder: Path, wanted: Sequence[str]) -> list[str]:
    """Return the wanted periods with no entry, no file, or a file whose sha256 differs."""
    records = read_manifest(folder)
    missing = []
    for period in wanted:
        record = records.get(period)
        if record is None:
            missing.append(period)
            continue
        path = folder / record.file
        if not path.is_file() or _sha256(path) != record.sha256:
            missing.append(period)
    return missing
