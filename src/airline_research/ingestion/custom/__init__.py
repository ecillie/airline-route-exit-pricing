"""Hand-maintained airport CBD distances: typed Parquet in the raw custom folder beside the CSV."""

from .ingest import ingest_custom as ingest_custom
from .reader import read_custom as read_custom
from .schema import CBD_SCHEMA as CBD_SCHEMA
