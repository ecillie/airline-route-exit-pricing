"""FRED monthly jet fuel price ingestion: one typed Parquet file under data/raw/jet_fuel."""

from .download import download_jet_fuel as download_jet_fuel
from .reader import read_jet_fuel as read_jet_fuel
from .schema import JET_FUEL_SCHEMA as JET_FUEL_SCHEMA
