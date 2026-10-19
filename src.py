"""Reusable pipelines for the BTS airline-market research project."""

from pathlib import Path

from airline_research.compatibility import install_legacy_imports

__version__ = "1.0.0"
__path__ = [str(Path(__file__).resolve().parent.joinpath("src"))]

install_legacy_imports()
