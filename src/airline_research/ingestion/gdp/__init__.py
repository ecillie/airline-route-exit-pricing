"""FRED quarterly GDP ingestion: one typed Parquet file under data/raw/gdp."""

from .download import download_gdp as download_gdp
from .reader import read_gdp as read_gdp
from .schema import GDP_SCHEMA as GDP_SCHEMA
