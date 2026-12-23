"""Hand-maintained airport CBD distances: typed Parquet beside the CSV under data/manual."""

from .ingest import ingest_custom as ingest_custom
from .reader import read_custom as read_custom
from .schema import CBD_SCHEMA as CBD_SCHEMA
