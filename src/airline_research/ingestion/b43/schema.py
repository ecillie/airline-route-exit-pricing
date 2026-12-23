"""Column names and types of the BTS Form 41 Schedule B-43 file, in real header order."""

import pyarrow as pa

HEADER = (
    "YEAR UNIQUE_CARRIER_NAME TAIL_NUMBER AIRCRAFT_STATUS OPERATING_STATUS MANUFACTURER"
    " AIRCRAFT_TYPE MODEL UNIQUE_CARRIER"
).split()

_INT32 = "YEAR".split()

_TYPES: dict[str, pa.DataType] = dict.fromkeys(_INT32, pa.int32())

B43_SCHEMA = pa.schema([pa.field(name, _TYPES.get(name, pa.string())) for name in HEADER])
