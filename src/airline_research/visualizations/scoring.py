"""Build the spectrum scoring workbook and diagnostics from the saved tables."""

import json
from pathlib import Path

import pandas as pd

from ..cleaning.business_model import METRIC_SPECS
from ..models.business_model import INDEX_NAMES, read_scoring_settings
from ..util.parquet_tables import read_table
from ..util.paths import cleaned_dir, models_dir

OUTPUT_FOLDER = "business_model_spectrum"
WORKBOOK_NAME = "business_model_spectrum.xlsx"
DIAGNOSTICS_NAME = "diagnostics.json"
_TOPIC = "business_model"


def _metric_definitions() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "index": metric.index,
                "metric": metric.name,
                "direction": "higher_to_fsnc" if metric.higher_is_fsnc else "higher_to_lcc",
                "source": metric.source,
                "description": metric.description,
                "implementation_status": metric.implementation_status,
            }
            for metric in METRIC_SPECS
        ]
    )


def _coverage(raw_metrics: pd.DataFrame) -> pd.DataFrame:
    rows = []
    total = len(raw_metrics)
    for metric in METRIC_SPECS:
        present = int(raw_metrics.get(metric.name, pd.Series(dtype=float)).notna().sum())
        rows.append(
            {
                "index": metric.index,
                "metric": metric.name,
                "carrier_years_present": present,
                "carrier_years_total": total,
                "coverage_ratio": present / total if total else 0,
            }
        )
    return pd.DataFrame(rows)


def _summary(carrier_scores: pd.DataFrame) -> pd.DataFrame:
    return carrier_scores[
        [
            "carrier",
            "carrier_name",
            "years_present",
            *[f"{index}_index" for index in INDEX_NAMES],
            "spectrum_score",
            "index_standard_deviation",
            "score_complete",
            "spectrum_side",
        ]
    ]


def write_scoring_workbook(
    output_path: Path,
    *,
    cleaned_base_dir: Path | None = None,
    models_base_dir: Path | None = None,
) -> None:
    """Write the scoring workbook to ``output_path`` without running the scoring model.

    The cleaned carrier-year table is read under ``cleaned_base_dir``, which defaults to
    ``cleaned_dir()``, and the score tables under ``models_base_dir``, which defaults to
    ``models_dir()``. All tables are read before the workbook is opened.
    """
    cleaned = cleaned_dir() if cleaned_base_dir is None else cleaned_base_dir
    models = models_dir() if models_base_dir is None else models_base_dir
    raw_metrics = read_table(_TOPIC, "carrier_year_raw_metrics", base_dir=cleaned)
    carrier_scores = read_table(_TOPIC, "carrier_spectrum_scores", base_dir=models)
    sheets = {
        "carrier_year_raw_metrics": raw_metrics,
        "carrier_year_metric_scores": read_table(_TOPIC, "metric_scores", base_dir=models),
        "carrier_year_index_scores": read_table(
            _TOPIC, "carrier_year_index_scores", base_dir=models
        ),
        "carrier_spectrum_scores": carrier_scores,
        "metric_coverage": _coverage(raw_metrics),
        "metric_definitions": _metric_definitions(),
        "spectrum_summary": _summary(carrier_scores),
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=name, index=False)


def write_scoring_reports(
    output_folder: Path,
    *,
    cleaned_base_dir: Path | None = None,
    models_base_dir: Path | None = None,
) -> tuple[Path, Path]:
    """Write the workbook and diagnostics into ``output_folder`` and return their paths.

    The tables are read as ``write_scoring_workbook`` reads them, and ``strict`` comes from
    the settings saved by the model run. Missing settings raise ``FileNotFoundError`` before
    anything is written.
    """
    cleaned = cleaned_dir() if cleaned_base_dir is None else cleaned_base_dir
    models = models_dir() if models_base_dir is None else models_base_dir
    settings = read_scoring_settings(models / _TOPIC / "carrier_spectrum_scores.parquet")
    workbook = output_folder / WORKBOOK_NAME
    write_scoring_workbook(workbook, cleaned_base_dir=cleaned, models_base_dir=models)

    raw_metrics = read_table(_TOPIC, "carrier_year_raw_metrics", base_dir=cleaned)
    carrier_scores = read_table(_TOPIC, "carrier_spectrum_scores", base_dir=models)
    diagnostics = {
        "method": "Lohmann and Koo (2013) six-index airline business-model spectrum",
        "normalization": (
            "Legacy Excel PERCENTRANK across all observed carrier-years for each metric; "
            "metric ranks averaged within six equally weighted indices; index scores averaged "
            "to form the spectrum score."
        ),
        "spectrum": {"lcc": 0, "fsnc": 1},
        "scope": "Scheduled domestic passenger service (T-100 class F)",
        "strict": settings["strict"],
        "carrier_years": len(raw_metrics),
        "carriers": int(raw_metrics["carrier"].nunique()),
        "complete_carrier_scores": int(carrier_scores["score_complete"].sum()),
    }
    diagnostics_path = output_folder / DIAGNOSTICS_NAME
    diagnostics_path.write_text(json.dumps(diagnostics, indent=2) + "\n", encoding="utf-8")
    return workbook, diagnostics_path
