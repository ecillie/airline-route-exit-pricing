"""Form 41 Schedule P-10 employees ingestion: typed Parquet per year in data/raw/p10."""

from .download import download_p10 as download_p10
from .reader import read_p10 as read_p10
from .schema import P10_SCHEMA as P10_SCHEMA
