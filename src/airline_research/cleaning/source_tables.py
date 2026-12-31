"""One cleaned table per raw period of a flight or fare source; a faulty period is refused."""

from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .carrier_corrections import correct_carriers
from .db1b.cleaner import _CLEANED as _DB1B_NAMES
from .on_time.cleaner import _CLEANED as _ON_TIME_NAMES
from .t100.cleaner import _CLEANED as _T100_NAMES

SOURCES: tuple[str, ...] = ("on_time", "t100", "t100_mark", "db1b")

# Raw name to cleaned name. The T-100 Market columns are all T-100 Segment columns too.
_NAMES = {
    "on_time": _ON_TIME_NAMES,
    "t100": _T100_NAMES,
    "t100_mark": _T100_NAMES,
    "db1b": _DB1B_NAMES,
}
_T100_CODES = ("ORIGIN", "DEST", "UNIQUE_CARRIER")
_CODES = {
    "on_time": ("Origin", "Dest", "Marketing_Airline_Network", "Operating_Airline"),
    "t100": _T100_CODES,
    "t100_mark": _T100_CODES,
    "db1b": ("Origin", "Dest", "TkCarrier", "OpCarrier", "RPCarrier"),
}
_NULLABLE = {pa.int32(): pd.Int32Dtype(), pa.int64(): pd.Int64Dtype()}


class FaultyPeriodError(ValueError):
    """A raw period holds rows that must not reach a cleaned table."""


def clean_period(source: str, period: str, data: Path) -> pd.DataFrame:
    """Return the cleaned table of one period, read from its raw Parquet file ``data``.

    Every raw row is kept. Text columns are categories. On-Time keeps the columns in use; the
    other sources keep every column. Known carrier faults of the raw data are corrected first.

    Raises:
        FaultyPeriodError: A code is blank or missing, or a row is repeated.
    """
    if source not in SOURCES:
        raise ValueError(f"Unknown source: {source!r}")
    # ParquetFile, so that no folder name is taken for a partition.
    table = correct_carriers(source, period, pq.ParquetFile(data).read())
    _check_codes(source, period, table)
    _check_repeats(source, period, table)
    return _convert(source, table)


def _check_codes(source: str, period: str, table: pa.Table) -> None:
    # call_function, because ty does not see the kernels pyarrow.compute creates at import.
    faulty = pa.repeat(False, table.num_rows)
    for name in _CODES[source]:
        codes = table[name]
        trimmed = pc.call_function("utf8_trim_whitespace", [codes])
        blank = pc.call_function("equal", [trimmed, ""])
        # Kleene logic, so that a missing code is true although comparing it gives a null.
        missing_or_blank = pc.call_function(
            "or_kleene", [pc.call_function("is_null", [codes]), blank]
        )
        faulty = pc.call_function("or", [faulty, missing_or_blank])
    rows = pc.call_function("sum", [faulty]).as_py()
    if rows:
        raise FaultyPeriodError(f"{source} {period}: blank or missing code in {rows} rows")


def _check_repeats(source: str, period: str, table: pa.Table) -> None:
    # A DB1B market ID names one row, so it also stands for an exact duplicate.
    keys, fault = (
        (["MktID"], "repeated market ID")
        if source == "db1b"
        else (table.column_names, "exact duplicate")
    )
    rows = table.num_rows - table.group_by(keys).aggregate([]).num_rows
    if rows:
        raise FaultyPeriodError(f"{source} {period}: {fault} in {rows} rows")


def _convert(source: str, table: pa.Table) -> pd.DataFrame:
    names = _NAMES[source]
    if source == "on_time":
        table = table.select(list(names))
    table = table.rename_columns([names[name] for name in table.column_names])
    if source == "on_time":
        for name in ("year", "month"):
            position = table.column_names.index(name)
            table = table.set_column(position, name, table[name].cast(pa.int32()))
    frame = table.to_pandas(strings_to_categorical=True)
    # pandas reads an integer column with nulls as float64, so those take a nullable integer.
    for field in table.schema:
        if pa.types.is_integer(field.type) and table[field.name].null_count:
            frame[field.name] = table[field.name].to_pandas(types_mapper=_NULLABLE.get)
    return frame
