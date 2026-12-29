"""BTS Marketing Carrier On-Time ingestion: typed Parquet per month under data/raw/on_time."""

from .download import download_on_time as download_on_time
from .reader import read_on_time as read_on_time
from .schema import MARKETING_SCHEMA as MARKETING_SCHEMA
