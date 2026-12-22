"""Convert the CSV/TXT members of a zip archive into verified zstd Parquet files."""

import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import IO

import pandas as pd
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq


def _csv_reader(stream: IO[bytes], columns: list[str]):
    return pacsv.open_csv(
        stream,
        read_options=pacsv.ReadOptions(column_names=columns, skip_rows=1, block_size=8 * 1024**2),
        parse_options=pacsv.ParseOptions(newlines_in_values=True),
        convert_options=pacsv.ConvertOptions(
            column_types={c: pa.string() for c in columns},
            strings_can_be_null=False,
            null_values=[],
        ),
    )


def convert_zip_members(
    source: Path,
    work: Path,
    *,
    check_headroom: Callable[[int], None],
    sha256: Callable[[Path], str],
) -> tuple[list[dict[str, object]], int]:
    """Write each CSV/TXT member of ``source`` to ``work/member_NNN.parquet``.

    Returns the manifest member records and the byte reservation. Every row group
    is verified against the source before its record is produced.
    """
    records: list[dict[str, object]] = []
    with zipfile.ZipFile(source) as archive:
        members = [
            m
            for m in archive.namelist()
            if m.lower().endswith((".csv", ".txt")) and not m.startswith("__MACOSX/")
        ]
        if not members:
            raise ValueError(f"No CSV/TXT member found in {source}")
        reservation = 2 * sum(archive.getinfo(m).file_size for m in members) + 1024**2 * len(
            members
        )
        check_headroom(reservation)
        for number, name in enumerate(members):
            with archive.open(name) as stream:
                columns = list(pd.read_csv(stream, nrows=0).columns)
            file = work / f"member_{number:03d}.parquet"
            rows, groups = 0, 0
            with archive.open(name) as stream:
                reader = _csv_reader(stream, columns)
                with pq.ParquetWriter(file, reader.schema, compression="zstd") as writer:
                    for batch in reader:
                        writer.write_batch(batch, row_group_size=batch.num_rows)
                        rows += batch.num_rows
                        groups += 1
                        check_headroom(0)
            parquet = pq.ParquetFile(file)
            with archive.open(name) as stream:
                verified_groups = 0
                for i, batch in enumerate(_csv_reader(stream, columns)):
                    if not parquet.read_row_group(i).equals(pa.Table.from_batches([batch])):
                        raise AssertionError(
                            f"Source/Parquet mismatch in {source.name}, {name}, batch {i}"
                        )
                    verified_groups += 1
            if verified_groups != groups or parquet.metadata.num_rows != rows:
                raise AssertionError("Source row coverage differs")
            parquet.close()
            records.append(
                {
                    "member": name,
                    "file": file.name,
                    "columns": columns,
                    "rows": rows,
                    "row_groups": groups,
                    "bytes": file.stat().st_size,
                    "mtime_ns": file.stat().st_mtime_ns,
                    "sha256": sha256(file),
                }
            )
    return records, reservation
