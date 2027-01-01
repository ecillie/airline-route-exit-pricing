"""One cleaned table per raw period of a source; a faulty period is refused."""

from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from ..ingestion.custom import CBD_SCHEMA
from ..ingestion.gdp import GDP_SCHEMA
from ..ingestion.jet_fuel import JET_FUEL_SCHEMA
from .airports.cleaner import _CLEANED as _AIRPORTS_NAMES
from .b43.cleaner import _CLEANED as _B43_NAMES
from .carrier_corrections import correct_carriers
from .db1b.cleaner import _CLEANED as _DB1B_NAMES
from .on_time.cleaner import _CLEANED as _ON_TIME_NAMES
from .p6.cleaner import _CLEANED as _P6_NAMES
from .p10.cleaner import _CLEANED as _P10_NAMES
from .p12.cleaner import _CLEANED as _P12_NAMES
from .t100.cleaner import _CLEANED as _T100_NAMES

SOURCES: tuple[str, ...] = (
    "on_time",
    "t100",
    "t100_mark",
    "db1b",
    "p12",
    "p6",
    "p10",
    "b43",
    "airports",
    "gdp",
    "jet_fuel",
    "custom",
)

# Raw name to cleaned name. The T-100 Market columns are all T-100 Segment columns too.
_NAMES = {
    "on_time": _ON_TIME_NAMES,
    "t100": _T100_NAMES,
    "t100_mark": _T100_NAMES,
    "db1b": _DB1B_NAMES,
    "p12": _P12_NAMES,
    "p6": _P6_NAMES,
    "p10": _P10_NAMES,
    "b43": _B43_NAMES,
    "airports": _AIRPORTS_NAMES,
    # The raw names of these three are already the cleaned names.
    "gdp": {name: name for name in GDP_SCHEMA.names},
    "jet_fuel": {name: name for name in JET_FUEL_SCHEMA.names},
    "custom": {name: name for name in CBD_SCHEMA.names},
}
_T100_CODES = ("ORIGIN", "DEST", "UNIQUE_CARRIER")
_CODES = {
    "on_time": ("Origin", "Dest", "Marketing_Airline_Network", "Operating_Airline"),
    "t100": _T100_CODES,
    "t100_mark": _T100_CODES,
    "db1b": ("Origin", "Dest", "TkCarrier", "OpCarrier", "RPCarrier"),
}
# The key columns, which together name one row. A blank key is refused; only other blank text of
# these sources becomes missing.
_FORM41_KEY = ("UNIQUE_CARRIER", "UNIQUE_CARRIER_ENTITY", "REGION", "YEAR", "QUARTER")
_KEYS = {
    "p12": _FORM41_KEY,
    "p6": _FORM41_KEY,
    "p10": ("YEAR", "UNIQUE_CARRIER", "ENTITY"),
    "b43": ("YEAR", "UNIQUE_CARRIER", "TAIL_NUMBER"),
    "airports": ("AIRPORT_SEQ_ID",),
    "gdp": ("observation_date",),
    "jet_fuel": ("observation_date",),
    "custom": ("carrier", "year", "airport"),
}
# Columns outside the key that must be filled too.
_ALSO_FILLED = {"airports": ("AIRPORT",), "gdp": ("gdp",), "jet_fuel": ("jet_fuel_price",)}
_NULLABLE = {pa.int32(): pd.Int32Dtype(), pa.int64(): pd.Int64Dtype()}


class FaultyPeriodError(ValueError):
    """A raw period holds rows that must not reach a cleaned table."""


def clean_period(source: str, period: str, data: Path) -> pd.DataFrame:
    """Return the cleaned table of one period, read from its raw Parquet file ``data``.

    Every raw row is kept. Text columns are categories. On-Time keeps the columns in use; the
    other sources keep every column. Known carrier faults of the raw data are corrected first.
    Blank text is missing, except in on_time, t100, t100_mark and db1b, which keep it.

    Raises:
        FaultyPeriodError: A code, key or required value is blank or missing, or a row or key is
            repeated.
    """
    if source not in SOURCES:
        raise ValueError(f"Unknown source: {source!r}")
    # ParquetFile, so that no folder name is taken for a partition.
    table = correct_carriers(source, period, pq.ParquetFile(data).read())
    _check_filled(source, period, table)
    _check_repeats(source, period, table)
    return _convert(source, table)


def _is_blank(text: pa.ChunkedArray) -> pa.ChunkedArray:
    """True where a text is empty after trimming, null where it is missing."""
    # call_function, because ty does not see the kernels pyarrow.compute creates at import.
    return pc.call_function("equal", [pc.call_function("utf8_trim_whitespace", [text]), ""])


def _check_filled(source: str, period: str, table: pa.Table) -> None:
    if source in _KEYS:
        required, kind = _KEYS[source] + _ALSO_FILLED.get(source, ()), "value"
    else:
        required, kind = _CODES[source], "code"
    faulty = pa.repeat(False, table.num_rows)
    for name in required:
        column = table[name]
        missing = pc.call_function("is_null", [column], pc.NullOptions(nan_is_null=True))
        # Only text can be blank, and only text can be trimmed.
        if pa.types.is_string(column.type):
            # Kleene logic, so that a missing text is true although comparing it gives a null.
            missing = pc.call_function("or_kleene", [missing, _is_blank(column)])
        faulty = pc.call_function("or", [faulty, missing])
    rows = pc.call_function("sum", [faulty]).as_py()
    if rows:
        raise FaultyPeriodError(f"{source} {period}: blank or missing {kind} in {rows} rows")


def _check_repeats(source: str, period: str, table: pa.Table) -> None:
    if source in _KEYS:
        keys, fault = list(_KEYS[source]), "repeated key"
    elif source == "db1b":
        # A DB1B market ID names one row, so it also stands for an exact duplicate.
        keys, fault = ["MktID"], "repeated market ID"
    else:
        keys, fault = table.column_names, "exact duplicate"
    rows = table.num_rows - table.group_by(keys).aggregate([]).num_rows
    if rows:
        raise FaultyPeriodError(f"{source} {period}: {fault} in {rows} rows")


def _blank_to_missing(table: pa.Table) -> pa.Table:
    for position, field in enumerate(table.schema):
        if pa.types.is_string(field.type):
            text = table[field.name]
            missing = pa.scalar(None, type=field.type)
            filled = pc.call_function("if_else", [_is_blank(text), missing, text])
            table = table.set_column(position, field, filled)
    return table


def _convert(source: str, table: pa.Table) -> pd.DataFrame:
    names = _NAMES[source]
    if source in _KEYS:
        table = _blank_to_missing(table)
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
