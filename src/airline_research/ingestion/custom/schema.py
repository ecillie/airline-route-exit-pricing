"""Column names and types of airport_cbd_distances.csv, in real header order."""

import pyarrow as pa

CBD_SCHEMA = pa.schema(
    [
        pa.field("carrier", pa.string()),
        pa.field("carrier_name", pa.string()),
        pa.field("year", pa.int32()),
        pa.field("airport", pa.string()),
        pa.field("airport_rank", pa.float64()),
        pa.field("departures", pa.float64()),
        pa.field("distance_to_cbd_miles", pa.float64()),
        pa.field("notes", pa.string()),
        pa.field("cbd_name", pa.string()),
        pa.field("distance_method", pa.string()),
        pa.field("source_url", pa.string()),
    ]
)

PERIOD = "airport_cbd_distances"
