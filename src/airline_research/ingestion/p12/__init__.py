"""Form 41 Schedule P-12 income statement ingestion: typed Parquet per year under data/raw/p12."""

from .download import download_p12 as download_p12
from .reader import read_p12 as read_p12
from .schema import P12_SCHEMA as P12_SCHEMA
