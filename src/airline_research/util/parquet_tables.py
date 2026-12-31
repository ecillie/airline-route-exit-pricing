"""Write and read tables under a data folder, one Parquet file per table in a topic folder.

Arrow cannot say which missing value an ``object`` column held, so each such column is stored
as one value type and the file metadata names what its nulls stand for. A float column also
keeps NaN apart from null, so it can hold NaN beside ``pd.NA`` or ``None``.
"""

import json
import logging
import os
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

logger = logging.getLogger(__name__)

_OBJECT_COLUMNS_KEY = b"airline_research.object_columns"
_MISSING = {"na": pd.NA, "nan": np.nan, "none": None}
_VALUE_TYPES = {
    "str": pa.string(),
    "float": pa.float64(),
    "int": pa.int64(),
    "bool": pa.bool_(),
}


def write_table(frame: pd.DataFrame, topic: str, table: str, *, base_dir: Path) -> Path:
    """Replace ``<base_dir>/<topic>/<table>.parquet`` with ``frame`` and return its path.

    The file is moved into place only after it reads back equal to ``frame``; otherwise
    ``ValueError`` is raised and any earlier file is left as it was. ``frame.attrs`` is not
    part of the comparison.
    """
    destination = _table_path(topic, table, base_dir)
    temp = destination.with_name(f".{destination.name}.tmp")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        try:
            pq.write_table(_to_arrow(frame), temp, compression="zstd")
            _check_equal(_read(temp), frame)
        except (AssertionError, OverflowError, TypeError, ValueError, pa.ArrowException) as error:
            raise ValueError(
                f"Table {topic}/{table} cannot be written to Parquet unchanged: {error}"
            ) from error
        os.replace(temp, destination)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    logger.debug(
        "wrote %s/%s: %d rows",
        topic,
        table,
        len(frame),
        extra={
            "path": destination,
            "rows": len(frame),
            "columns": len(frame.columns),
            "topic": topic,
            "table": table,
        },
    )
    return destination


def read_table(topic: str, table: str, *, base_dir: Path) -> pd.DataFrame:
    """Return the frame ``write_table`` stored for ``topic`` and ``table``."""
    return _read(_table_path(topic, table, base_dir))


def _table_path(topic: str, table: str, base_dir: Path) -> Path:
    return base_dir / topic / f"{table}.parquet"


def _to_arrow(frame: pd.DataFrame) -> pa.Table:
    positions = [i for i, dtype in enumerate(frame.dtypes) if dtype == np.dtype(object)]
    placeholder = frame.copy()
    for position in positions:
        placeholder.isetitem(position, pd.Series(None, index=frame.index, dtype=object))
    result = pa.Table.from_pandas(placeholder)

    missing_by_column = {}
    for position in positions:
        name = str(frame.columns[position])
        array, missing_by_column[name] = _encode_object_column(name, frame.iloc[:, position])
        result = result.set_column(position, name, array)
    result = _type_empty_categories_as_text(result)
    metadata = {
        **(result.schema.metadata or {}),
        _OBJECT_COLUMNS_KEY: json.dumps(missing_by_column).encode(),
    }
    return result.replace_schema_metadata(metadata)


def _type_empty_categories_as_text(table: pa.Table) -> pa.Table:
    """Give each category column without categories the string type a text category has.

    Arrow finds no value to take a type from and picks the null type, which Parquet cannot
    read back as a category.
    """
    for position, field in enumerate(table.schema):
        if pa.types.is_dictionary(field.type) and pa.types.is_null(field.type.value_type):
            text = pa.dictionary(field.type.index_type, pa.string(), field.type.ordered)
            table = table.set_column(position, field.name, table.column(position).cast(text))
    return table


def _encode_object_column(name: str, column: pd.Series) -> tuple[pa.Array, str]:
    """Return the column as one Arrow type, and the key of ``_MISSING`` its nulls stand for."""
    kinds = [_kind(value) for value in column]
    value_types = set(kinds) - set(_MISSING)
    missing = set(kinds) & set(_MISSING)
    if not value_types and len(missing) > 1:
        value_types = {"float"}
    if len(value_types) > 1:
        raise ValueError(f"object column {name!r} mixes {sorted(value_types)}")
    value_type = next(iter(value_types), None)

    # NaN stays a float value in a float column, so it does not need the null.
    nulled = missing - {"nan"} if value_type == "float" else missing
    if len(nulled) > 1:
        raise ValueError(f"object column {name!r} mixes missing values {sorted(nulled)}")

    values = [None if kind in nulled else value for value, kind in zip(column, kinds, strict=True)]
    arrow_type = pa.null() if value_type is None else _VALUE_TYPES[value_type]
    return pa.array(values, type=arrow_type, from_pandas=False), next(iter(nulled), "none")


def _kind(value: object) -> str:
    if value is pd.NA:
        return "na"
    if value is None:
        return "none"
    if isinstance(value, str):
        return "str"
    if isinstance(value, bool | np.bool_):
        return "bool"
    if isinstance(value, int | np.integer):
        return "int"
    if isinstance(value, float | np.floating):
        return "nan" if np.isnan(value) else "float"
    raise ValueError(f"unsupported value in an object column: {value!r}")


def _read(path: Path) -> pd.DataFrame:
    stored = pq.ParquetFile(path).read()
    frame = stored.to_pandas()
    missing_by_column = json.loads(stored.schema.metadata[_OBJECT_COLUMNS_KEY])
    for name, missing in missing_by_column.items():
        values = [
            _MISSING[missing] if value is None else value
            for value in stored.column(name).to_pylist()
        ]
        frame[name] = pd.Series(values, index=frame.index, dtype=object)
    return frame


def _check_equal(actual: pd.DataFrame, expected: pd.DataFrame) -> None:
    pd.testing.assert_frame_equal(
        actual, expected, check_exact=True, check_index_type=True, check_column_type=True
    )
    # assert_frame_equal treats 1 and 1.0, or NaN and pd.NA, as equal among Python objects.
    for (name, left), (_, right) in zip(
        _object_values(actual), _object_values(expected), strict=True
    ):
        if [_kind(value) for value in left] != [_kind(value) for value in right]:
            raise ValueError(f"{name!r} changes value types")


def _object_values(frame: pd.DataFrame) -> Iterator[tuple[object, pd.Series | pd.Index]]:
    """Yield the name and values of each ``object`` index level and column."""
    levels = [frame.index.get_level_values(i) for i in range(frame.index.nlevels)]
    for values in [*levels, *(column for _, column in frame.items())]:
        if values.dtype == np.dtype(object):
            yield values.name, values
