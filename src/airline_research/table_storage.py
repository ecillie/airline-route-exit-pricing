"""Save cleaned tables and datasets in this project's Databricks volumes, and read them back.

Each folder holds ``data.parquet`` and ``record.json``. The record says what the data must hash
to, so a table is read only when its file matches. Local files live only in a temporary folder.
Databricks errors pass through unchanged.
"""

import io
import json
import logging
import tempfile
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from databricks.sdk.errors import NotFound

from airline_research.ingestion.common.manifest import _sha256
from airline_research.storage import (
    DATA_NAME,
    RECORD_NAME,
    ChecksumError,
    Files,
    _copy_and_hash,
    _is_published,
    _open_remote,
    _partitions,
    _read_payload,
)
from airline_research.util import parquet_tables
from airline_research.util.paths import (
    CLEANED_ROOT,
    DATASETS_ROOT,
    cleaned_table_dir,
    dataset_table_dir,
)

logger = logging.getLogger(__name__)

# The table name that makes parquet_tables write DATA_NAME.
_TABLE = Path(DATA_NAME).stem


@dataclass(frozen=True)
class TableInput:
    """A folder a table was built from, and the SHA-256 of the data it held then."""

    folder: str
    sha256: str


@dataclass(frozen=True)
class TableRecord:
    """What ``record.json`` says about the data beside it."""

    file: str
    rows: int
    sha256: str
    inputs: tuple[TableInput, ...]
    saved_at: str


def save_table(
    files: Files, frame: pd.DataFrame, folder: str, *, inputs: Sequence[TableInput]
) -> TableRecord:
    """Replace the table in ``folder`` with ``frame`` and return its record.

    ``folder`` must be one that ``cleaned_table_dir`` or ``dataset_table_dir`` gives, and Parquet
    must hold ``frame`` unchanged; otherwise ``ValueError`` is raised and nothing is uploaded.

    The data is uploaded first, read back and hashed, and the record is written last. After a
    ``ChecksumError`` no record was written: an older record stays and no longer matches the
    data, so reads raise ``ChecksumError`` until the table is saved again.
    """
    topic = _topic(folder)
    data_path = f"{folder}/{DATA_NAME}"
    with tempfile.TemporaryDirectory() as temporary:
        data = parquet_tables.write_table(frame, topic, _TABLE, base_dir=Path(temporary))
        record = TableRecord(
            file=DATA_NAME,
            rows=len(frame),
            sha256=_sha256(data),
            inputs=tuple(inputs),
            saved_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )
        with data.open("rb") as handle:
            files.upload(data_path, handle, overwrite=True)
    with _open_remote(files, data_path) as stream:
        _check(_copy_and_hash(stream), record, data_path)
    payload = json.dumps(asdict(record), indent=2, sort_keys=True) + "\n"
    files.upload(f"{folder}/{RECORD_NAME}", io.BytesIO(payload.encode()), overwrite=True)
    logger.info("Saved %d rows to %s", record.rows, folder)
    return record


def read_table(files: Files, folder: str) -> pd.DataFrame:
    """Return the table saved in ``folder``.

    A table never saved raises ``NotFound``, and data that differs from its record raises
    ``ChecksumError``.
    """
    topic = _topic(folder)
    record = read_table_record(files, folder)
    data_path = f"{folder}/{DATA_NAME}"
    with tempfile.TemporaryDirectory() as temporary:
        data = Path(temporary) / topic / DATA_NAME
        data.parent.mkdir(parents=True)
        with _open_remote(files, data_path) as stream, data.open("wb") as target:
            _check(_copy_and_hash(stream, target), record, data_path)
        return parquet_tables.read_table(topic, _TABLE, base_dir=Path(temporary))


def read_table_record(files: Files, folder: str) -> TableRecord:
    """Return the record in ``folder`` without downloading its data.

    A table never saved raises ``NotFound``.
    """
    fields = json.loads(_read_payload(files, folder))
    inputs = tuple(TableInput(**item) for item in fields.pop("inputs"))
    return TableRecord(**fields, inputs=inputs)


def changed_inputs(files: Files, record: TableRecord) -> list[TableInput]:
    """The inputs of ``record``, in recorded order, that differ from what they were when saved.

    An input has changed when its folder has no ``record.json`` or one with another SHA-256.
    Only records are downloaded. A raw period published since the save is not reported,
    because it is not among the recorded inputs.
    """
    changed = []
    for item in record.inputs:
        try:
            payload = _read_payload(files, item.folder)
        except NotFound:
            changed.append(item)
            continue
        if json.loads(payload)["sha256"] != item.sha256:
            changed.append(item)
    return changed


def saved_periods(files: Files, source: str) -> list[str]:
    """The periods of the cleaned table of ``source`` that have a record, sorted.

    A table with no saved period has none.
    """
    periods = _partitions(files, cleaned_table_dir(source), "period=")
    return sorted(
        period
        for period in periods
        if _is_published(files, f"{cleaned_table_dir(source, period)}/{RECORD_NAME}")
    )


def _check(actual: str, record: TableRecord, subject: str) -> None:
    if actual != record.sha256:
        raise ChecksumError(f"{subject} has SHA-256 {actual}, but its record has {record.sha256}")


def _topic(folder: str) -> str:
    """``folder`` below the project's schema; ``ValueError`` if it is not a table folder."""
    expected = None
    match folder.split("/"):
        case [*root, source] if "/".join(root) == CLEANED_ROOT:
            expected = cleaned_table_dir(source)
        case [*root, source, period] if "/".join(root) == CLEANED_ROOT:
            expected = cleaned_table_dir(source, period.removeprefix("period="))
        case [*root, dataset, table] if "/".join(root) == DATASETS_ROOT:
            expected = dataset_table_dir(dataset, table)
    if folder != expected:
        raise ValueError(f"{folder} is not a cleaned or datasets table folder")
    return folder.removeprefix(CLEANED_ROOT.removesuffix("cleaned"))
