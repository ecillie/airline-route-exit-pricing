"""Column names and types of the BTS Form 41 Schedule P-12 file, in real header order."""

import pyarrow as pa

HEADER = (
    "TRANS_REV_PAX PROP_BAG RES_CANCEL_FEES OP_REVENUES OP_EXPENSES UNIQUE_CARRIER "
    "UNIQUE_CARRIER_NAME UNIQUE_CARRIER_ENTITY REGION YEAR QUARTER"
).split()

_FLOAT64 = "TRANS_REV_PAX PROP_BAG RES_CANCEL_FEES OP_REVENUES OP_EXPENSES".split()
_INT32 = "YEAR QUARTER".split()

_TYPES: dict[str, pa.DataType] = {
    **dict.fromkeys(_FLOAT64, pa.float64()),
    **dict.fromkeys(_INT32, pa.int32()),
}

P12_SCHEMA = pa.schema([pa.field(name, _TYPES.get(name, pa.string())) for name in HEADER])
