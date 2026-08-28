"""Attach business-model spectrum categories to the flight panel."""

from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCORE_PATH = (
    PROJECT_ROOT
    / "output"
    / "business_model_spectrum"
    / "spectrum_summary.csv"
)

CARRIER_TYPE_BY_SPECTRUM_SIDE = {
    "closer_to_lcc": "lcc",
    "partial_closer_to_lcc": "hybrid",
    "closer_to_fsnc": "legacy",
    "partial_closer_to_fsnc": "hybrid",
}


def add_carrier_type(
    flights: pd.DataFrame,
    score_path: str | Path = DEFAULT_SCORE_PATH,
) -> pd.DataFrame:
    """Merge spectrum scores and auditable carrier-type indicators."""
    carrier_score = pd.read_csv(
        score_path,
        usecols=["carrier", "spectrum_score", "spectrum_side"],
    )
    carrier_score["carrier_type"] = carrier_score["spectrum_side"].map(
        CARRIER_TYPE_BY_SPECTRUM_SIDE
    ).fillna("unclassified")

    flights = flights.merge(
        carrier_score[
            ["carrier", "spectrum_score", "spectrum_side", "carrier_type"]
        ],
        on="carrier",
        how="left",
        validate="many_to_one",
    )
    flights["carrier_type"] = flights["carrier_type"].fillna("unclassified")

    flights["is_lcc"] = (flights["carrier_type"] == "lcc").astype("int8")
    flights["is_hybrid"] = (flights["carrier_type"] == "hybrid").astype(
        "int8"
    )
    flights["is_legacy"] = (flights["carrier_type"] == "legacy").astype(
        "int8"
    )
    flights["is_carrier_type_classified"] = (
        flights["carrier_type"] != "unclassified"
    ).astype("int8")

    return flights
