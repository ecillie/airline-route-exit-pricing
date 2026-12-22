"""Column names and types of the BTS Form 41 Schedule P-10 file, in real header order."""

import pyarrow as pa

HEADER = (
    "YEAR UNIQUE_CARRIER UNIQUE_CARRIER_NAME ENTITY PILOTS_COPILOTS OTHER_FLT_PERS TOTAL"
).split()

_INT32 = "YEAR".split()
_INT64 = "PILOTS_COPILOTS OTHER_FLT_PERS TOTAL".split()

_TYPES: dict[str, pa.DataType] = {
    **dict.fromkeys(_INT32, pa.int32()),
    **dict.fromkeys(_INT64, pa.int64()),
}

P10_SCHEMA = pa.schema([pa.field(name, _TYPES.get(name, pa.string())) for name in HEADER])
