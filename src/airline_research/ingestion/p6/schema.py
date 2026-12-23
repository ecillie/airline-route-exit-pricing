"""Column names and types of the BTS Form 41 Schedule P-6 file, in real header order."""

import pyarrow as pa

HEADER = (
    "SALARIES_BENEFITS UNIQUE_CARRIER UNIQUE_CARRIER_NAME UNIQUE_CARRIER_ENTITY REGION YEAR QUARTER"
).split()

_INT32 = "YEAR QUARTER".split()

_TYPES: dict[str, pa.DataType] = {
    "SALARIES_BENEFITS": pa.float64(),
    **dict.fromkeys(_INT32, pa.int32()),
}

P6_SCHEMA = pa.schema([pa.field(name, _TYPES.get(name, pa.string())) for name in HEADER])
