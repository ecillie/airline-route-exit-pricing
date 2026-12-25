"""Attach business-model spectrum categories to the flight panel."""

from pathlib import Path
from types import MappingProxyType

import pandas as pd

from ...util.parquet_tables import read_table
from ...util.paths import models_dir

PROJECT_ROOT = Path(__file__).absolute().parents[4]

CARRIER_TYPE_BY_SPECTRUM_SIDE = MappingProxyType(
    {
        "closer_to_lcc": "lcc",
        "partial_closer_to_lcc": "hybrid",
        "closer_to_fsnc": "legacy",
        "partial_closer_to_fsnc": "hybrid",
    }
)


def default_score_path() -> Path:
    return models_dir() / "business_model" / "carrier_spectrum_scores.parquet"


def add_carrier_type(
    flights: pd.DataFrame,
    score_path: str | Path | None = None,
) -> pd.DataFrame:
    path = default_score_path() if score_path is None else Path(score_path)
    if path.suffix != ".parquet":
        raise ValueError(f"Carrier scores must be a Parquet table, not {path}")
    carrier_score = read_table(path.parent.name, path.stem, base_dir=path.parent.parent)
    carrier_score["carrier_type"] = (
        carrier_score["spectrum_side"].map(CARRIER_TYPE_BY_SPECTRUM_SIDE).fillna("unclassified")
    )

    flights = flights.merge(
        carrier_score[["carrier", "spectrum_score", "spectrum_side", "carrier_type"]],
        on="carrier",
        how="left",
        validate="many_to_one",
    )
    flights["carrier_type"] = flights["carrier_type"].fillna("unclassified")

    flights["is_lcc"] = (flights["carrier_type"] == "lcc").astype("int8")
    flights["is_hybrid"] = (flights["carrier_type"] == "hybrid").astype("int8")
    flights["is_legacy"] = (flights["carrier_type"] == "legacy").astype("int8")
    flights["is_carrier_type_classified"] = (flights["carrier_type"] != "unclassified").astype(
        "int8"
    )

    return flights
