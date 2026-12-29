"""T-100 Domestic Market ingestion: typed Parquet per year under data/raw/t100_mark."""

from .download import download_t100_mark as download_t100_mark
from .reader import read_t100_mark as read_t100_mark
from .schema import T100_MARK_SCHEMA as T100_MARK_SCHEMA
