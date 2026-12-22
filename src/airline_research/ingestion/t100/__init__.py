"""T-100 Domestic Segment ingestion: typed Parquet per year under data/raw/t100."""

from .download import download_t100 as download_t100
from .reader import read_t100 as read_t100
from .schema import T100_SCHEMA as T100_SCHEMA
