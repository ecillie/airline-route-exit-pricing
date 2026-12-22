"""Convert the hand-maintained CBD distances CSV into typed Parquet with a manifest entry."""

import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from ...util.paths import raw_dir
from ..common.manifest import _sha256, record_period
from .schema import CBD_SCHEMA, PERIOD


def _failing_column(error: pa.ArrowInvalid) -> str:
    """Name the column from Arrow's zero-based ``In CSV column #N`` message."""
    match = re.search(r"CSV column #(\d+)", str(error))
    return CBD_SCHEMA.names[int(match[1])] if match else "(unknown)"


def ingest_custom(csv_path: Path, folder: Path | None = None) -> str:
    """Write ``csv_path`` as typed Parquet into ``folder`` and record its checksum.

    The CSV is left untouched. A rejected CSV leaves the previous Parquet and manifest intact.
    Returns the period key.
    """
    folder = raw_dir() / "custom" if folder is None else folder
    folder.mkdir(parents=True, exist_ok=True)
    staged = folder / f".{PERIOD}.parquet.stage"
    try:
        header = pacsv.open_csv(csv_path).schema.names
        if header != CBD_SCHEMA.names:
            raise ValueError(
                f"CSV columns differ from schema in {csv_path}: "
                f"unexpected {sorted(set(header) - set(CBD_SCHEMA.names))}, "
                f"missing {sorted(set(CBD_SCHEMA.names) - set(header))}, "
                f"expected order {CBD_SCHEMA.names}"
            )
        try:
            table = pacsv.read_csv(
                csv_path,
                convert_options=pacsv.ConvertOptions(
                    column_types={field.name: field.type for field in CBD_SCHEMA}
                ),
            )
        except pa.ArrowInvalid as error:
            raise ValueError(
                f"Cannot parse column {_failing_column(error)} of {csv_path}: {error}"
            ) from error
        pq.write_table(table.cast(CBD_SCHEMA), staged, compression="zstd")
        record_period(
            folder,
            PERIOD,
            staged,
            rows=table.num_rows,
            url=os.path.relpath(csv_path, folder),
            downloaded_at=datetime.now(UTC).isoformat(timespec="seconds"),
            source_sha256=_sha256(csv_path),
        )
    finally:
        staged.unlink(missing_ok=True)
    return PERIOD
