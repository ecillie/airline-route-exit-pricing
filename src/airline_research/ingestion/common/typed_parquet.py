"""Stream one CSV/TXT zip member into a single typed zstd Parquet file."""

import csv
import io
import os
import zipfile
from collections.abc import Collection
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq


def _select_member(archive: zipfile.ZipFile, source: Path, member: str | None) -> str:
    if member is not None:
        if member not in archive.namelist():
            raise ValueError(f"Member {member!r} not found in {source}")
        return member
    members = [
        m
        for m in archive.namelist()
        if m.lower().endswith((".csv", ".txt")) and not m.startswith("__MACOSX/")
    ]
    if len(members) != 1:
        raise ValueError(f"Expected exactly one CSV/TXT member in {source}, found {members}")
    return members[0]


def _read_header(archive: zipfile.ZipFile, name: str) -> list[str]:
    with archive.open(name) as stream:
        text = io.TextIOWrapper(stream, encoding="utf-8-sig", errors="replace", newline="")
        return next(csv.reader(text), [])


def convert_zip_member_to_parquet(
    source: Path,
    destination: Path,
    schema: pa.Schema,
    *,
    member: str | None = None,
    block_bytes: int = 8 * 1024**2,
    ignore_columns: Collection[str] = (),
) -> int:
    """Write one CSV/TXT member of ``source`` to ``destination`` as Parquet typed by ``schema``.

    The member is read in blocks of ``block_bytes`` and written batch by batch. The file is
    built beside ``destination`` and moved into place only once it is complete and its row
    count matches the batches read. Returns the row count.

    CSV header names are matched with surrounding whitespace stripped.

    ``ignore_columns`` names CSV columns the schema deliberately omits, such as the unnamed
    column a trailing comma on every row creates. They are skipped and not written; naming a
    column the CSV lacks or the schema requires raises ``ValueError``.
    """
    temp = destination.with_name(f".{destination.name}.tmp")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with (
            zipfile.ZipFile(source) as archive,
            archive.open(_select_member(archive, source, member)) as stream,
        ):
            types = {field.name: field.type for field in schema}
            column_types = {
                raw: types[raw.strip()]
                for raw in _read_header(archive, stream.name)
                if raw.strip() in types
            }
            reader = pacsv.open_csv(
                stream,
                read_options=pacsv.ReadOptions(block_size=block_bytes),
                parse_options=pacsv.ParseOptions(newlines_in_values=True),
                convert_options=pacsv.ConvertOptions(column_types=column_types),
            )
            names = [raw.strip() for raw in reader.schema.names]
            header = set(names)
            expected = set(schema.names)
            ignored = set(ignore_columns)
            if ignored - header or ignored & expected:
                raise ValueError(
                    f"Ignored columns invalid for {source}: "
                    f"not in CSV {sorted(ignored - header)}, required by schema "
                    f"{sorted(ignored & expected)}"
                )
            header -= ignored
            if header != expected:
                raise ValueError(
                    f"CSV columns differ from schema in {source}: "
                    f"unexpected {sorted(header - expected)}, missing {sorted(expected - header)}"
                )
            rows = 0
            with pq.ParquetWriter(temp, schema, compression="zstd") as writer:
                for batch in reader:
                    table = pa.Table.from_batches([batch]).rename_columns(names)
                    table = table.select(schema.names)
                    writer.write_table(table.cast(schema), row_group_size=batch.num_rows)
                    rows += batch.num_rows
        if pq.ParquetFile(temp).metadata.num_rows != rows:
            raise ValueError(f"Row count mismatch writing {destination}")
        os.replace(temp, destination)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return rows
