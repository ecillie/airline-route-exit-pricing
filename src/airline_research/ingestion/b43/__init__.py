"""Form 41 Schedule B-43 aircraft inventory ingestion: typed Parquet per year in data/raw/b43."""

from .download import download_b43 as download_b43
from .reader import read_b43 as read_b43
from .schema import B43_SCHEMA as B43_SCHEMA
