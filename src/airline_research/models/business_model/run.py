"""Write the business-model scores of the cleaned carrier-year raw metrics."""

import json
from pathlib import Path
from typing import TypedDict

from ...util.parquet_tables import read_table, write_table
from ...util.paths import cleaned_dir, models_dir
from .scoring import score_business_models

_TOPIC = "business_model"
_TABLE = "carrier_year_raw_metrics"
_CLEANING_COMMAND = "uv run python -m airline_research.cleaning.run_all --only business_model"
_MODEL_COMMAND = "uv run airline-research model --only business_model"


class ScoringRunSettings(TypedDict):
    strict: bool


def read_scoring_settings(scores_path: Path) -> ScoringRunSettings:
    """Return the settings of the run that wrote the carrier scores table at ``scores_path``.

    A missing settings file raises ``FileNotFoundError``.
    """
    path = _settings_path(scores_path)
    if not path.is_file():
        raise FileNotFoundError(
            f"Run settings {path} are missing; rerun the model with `{_MODEL_COMMAND}`."
        )
    return ScoringRunSettings(**json.loads(path.read_text(encoding="utf-8")))


def _settings_path(scores_path: Path) -> Path:
    return scores_path.with_suffix(".settings.json")


def run_scoring_model(
    *,
    percentile_decimals: int | None = 3,
    strict: bool = False,
    cleaned_base_dir: Path | None = None,
    base_dir: Path | None = None,
) -> dict[str, Path]:
    """Write the three score tables and return their paths by table name.

    The cleaned table is read under ``cleaned_base_dir``, which defaults to
    ``cleaned_dir()``, and the scores are written under ``base_dir``, which defaults to
    ``models_dir()``. The settings of the run are written beside the carrier scores table,
    where ``read_scoring_settings`` reads them. A missing cleaned table raises
    ``FileNotFoundError``. The tables are written after all the scoring succeeds, so a scoring
    failure leaves the earlier files as they were. A failed write leaves no settings file.
    """
    source = cleaned_dir() if cleaned_base_dir is None else cleaned_base_dir
    path = source / _TOPIC / f"{_TABLE}.parquet"
    if not path.is_file():
        raise FileNotFoundError(
            f"Cleaned table {path} is missing; create it with `{_CLEANING_COMMAND}`."
        )

    results = score_business_models(
        read_table(_TOPIC, _TABLE, base_dir=source),
        decimals=percentile_decimals,
        strict=strict,
    )
    tables = {
        "metric_scores": results.metric_scores,
        "carrier_year_index_scores": results.carrier_year_indices,
        "carrier_spectrum_scores": results.carrier_scores,
    }
    destination = models_dir() if base_dir is None else base_dir
    settings_path = _settings_path(destination / _TOPIC / "carrier_spectrum_scores.parquet")
    # Removed first, so a write that fails never leaves one run's settings beside another's scores.
    settings_path.unlink(missing_ok=True)
    paths = {
        name: write_table(table, _TOPIC, name, base_dir=destination)
        for name, table in tables.items()
    }
    settings_path.write_text(
        json.dumps(ScoringRunSettings(strict=strict), indent=2) + "\n", encoding="utf-8"
    )
    return paths
