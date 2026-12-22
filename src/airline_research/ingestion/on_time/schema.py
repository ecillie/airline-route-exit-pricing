"""Column names and types of the BTS Marketing Carrier On-Time file, in real header order."""

import pyarrow as pa

HEADER = (
    "YEAR MONTH MKT_UNIQUE_CARRIER OP_UNIQUE_CARRIER ORIGIN DEST DEP_DELAY_NEW DEP_DEL15 "
    "ARR_DELAY_NEW ARR_DEL15 CANCELLED DIVERTED"
).split()

_INT32 = "YEAR MONTH".split()
_STRING = "MKT_UNIQUE_CARRIER OP_UNIQUE_CARRIER ORIGIN DEST".split()
_FLOAT64 = "DEP_DELAY_NEW DEP_DEL15 ARR_DELAY_NEW ARR_DEL15 CANCELLED DIVERTED".split()

_TYPES: dict[str, pa.DataType] = {
    **dict.fromkeys(_INT32, pa.int32()),
    **dict.fromkeys(_STRING, pa.string()),
    **dict.fromkeys(_FLOAT64, pa.float64()),
}

ON_TIME_SCHEMA = pa.schema([pa.field(name, _TYPES[name]) for name in HEADER])
