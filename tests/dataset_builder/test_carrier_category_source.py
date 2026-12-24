"""The panel builder takes carrier categories from the saved scoring model table."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from airline_research.dataset_builder import final_pipeline
from airline_research.dataset_builder.assign_carrier_category import add_carrier_type
from airline_research.dataset_builder.commands import domain
from airline_research.util import paths
from airline_research.util.parquet_tables import write_table

SCORES = pd.DataFrame(
    {
        "carrier": ["NK", "F9", "DL", "AS", "XX"],
        "spectrum_score": [0.1, 0.4, 0.9, 0.6, np.nan],
        "spectrum_side": [
            "closer_to_lcc",
            "partial_closer_to_lcc",
            "closer_to_fsnc",
            "partial_closer_to_fsnc",
            "incomplete",
        ],
    }
)


def write_scores(models_dir: Path) -> Path:
    return write_table(SCORES, "business_model", "carrier_spectrum_scores", base_dir=models_dir)


def flight_rows() -> pd.DataFrame:
    return pd.DataFrame({"carrier": ["DL", "NK", "ZZ", "F9", "XX", "AS", "NK"]})


def test_default_categories_come_from_the_model_table(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)
    write_scores(tmp_path / "data" / "models")

    result = add_carrier_type(flight_rows())

    assert result["carrier"].tolist() == ["DL", "NK", "ZZ", "F9", "XX", "AS", "NK"]
    assert result["carrier_type"].tolist() == [
        "legacy",
        "lcc",
        "unclassified",
        "hybrid",
        "unclassified",
        "hybrid",
        "lcc",
    ]
    assert result["is_lcc"].tolist() == [0, 1, 0, 0, 0, 0, 1]
    assert result["is_hybrid"].tolist() == [0, 0, 0, 1, 0, 1, 0]
    assert result["is_legacy"].tolist() == [1, 0, 0, 0, 0, 0, 0]
    assert result["is_carrier_type_classified"].tolist() == [1, 1, 0, 1, 0, 1, 1]
    np.testing.assert_array_equal(
        result["spectrum_score"], [0.9, 0.1, np.nan, 0.4, np.nan, 0.6, 0.1]
    )


def test_every_default_score_path_is_the_model_table(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)
    monkeypatch.setattr(final_pipeline, "default_project_root", lambda: tmp_path)
    table = write_scores(tmp_path / "data" / "models")

    assert domain.default_score_path() == table
    assert domain.FinalBuildOptions().score_path == table
    assert final_pipeline.default_score_path(tmp_path) == table
    assert final_pipeline.build_parser().parse_args([]).score_path == table


def test_score_path_selects_another_models_folder(tmp_path):
    table = write_scores(tmp_path / "elsewhere")

    result = add_carrier_type(flight_rows(), score_path=str(table))

    assert result["carrier_type"].tolist()[:2] == ["legacy", "lcc"]


def test_a_csv_score_path_is_refused_even_beside_the_table(tmp_path):
    csv = write_scores(tmp_path).with_suffix(".csv")
    SCORES.to_csv(csv, index=False)

    with pytest.raises(ValueError, match="Parquet"):
        add_carrier_type(flight_rows(), score_path=csv)
