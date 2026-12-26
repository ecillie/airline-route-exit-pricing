"""Column names and types of the recorded quarterly GDP file."""

import pyarrow as pa

GDP_SCHEMA = pa.schema(
    [pa.field("observation_date", pa.timestamp("ms")), pa.field("gdp", pa.float64())]
)
