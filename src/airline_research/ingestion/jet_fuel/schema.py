"""Column names and types of the recorded monthly jet fuel price file."""

import pyarrow as pa

JET_FUEL_SCHEMA = pa.schema(
    [pa.field("observation_date", pa.timestamp("ms")), pa.field("jet_fuel_price", pa.float64())]
)
