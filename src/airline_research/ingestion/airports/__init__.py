"""BTS airports master coordinate ingestion: one typed Parquet file under data/raw/airports."""

from .download import download_master as download_master
from .reader import read_master as read_master
from .schema import MASTER_SCHEMA as MASTER_SCHEMA
