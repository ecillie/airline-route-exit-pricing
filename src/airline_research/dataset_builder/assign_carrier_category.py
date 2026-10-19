"""Attach business-model spectrum categories to the flight panel."""

from pathlib import Path
from types import MappingProxyType

import pandas as pd

from ..paths import resolve_legacy_default_path

PROJECT_ROOT = Path(__file__).absolute().parents[3]
DEFAULT_SCORE_PATH = (
    PROJECT_ROOT / "output" / "business_model_spectrum" / "spectrum_summary.csv"
)

CARRIER_TYPE_BY_SPECTRUM_SIDE = MappingProxyType(
    {
        "closer_to_lcc": "lcc",
        "partial_closer_to_lcc": "hybrid",
        "closer_to_fsnc": "legacy",
        "partial_closer_to_fsnc": "hybrid",
    }
)


def add_carrier_type(
    flights: pd.DataFrame,
    score_path: str | Path = DEFAULT_SCORE_PATH,
) -> pd.DataFrame:
    score_path = resolve_legacy_default_path(
        score_path,
        DEFAULT_SCORE_PATH,
        "output",
        "business_model_spectrum",
        "spectrum_summary.csv",
    )
    carrier_score = pd.read_csv(
        score_path,
        usecols=pd.Index(("carrier", "spectrum_score", "spectrum_side")),
    )
    carrier_score["carrier_type"] = (
        carrier_score["spectrum_side"]
        .map(CARRIER_TYPE_BY_SPECTRUM_SIDE)
        .fillna("unclassified")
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
    flights["is_carrier_type_classified"] = (
        flights["carrier_type"] != "unclassified"
    ).astype("int8")

    return flights
