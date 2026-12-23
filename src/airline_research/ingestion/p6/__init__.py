"""Form 41 Schedule P-6 salaries and benefits ingestion: typed Parquet per year in data/raw/p6."""

from .download import download_p6 as download_p6
from .reader import read_p6 as read_p6
from .schema import P6_SCHEMA as P6_SCHEMA
