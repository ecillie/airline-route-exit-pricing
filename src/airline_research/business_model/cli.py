"""Command-line orchestration and output for spectrum scoring."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ..models.business_model import INDEX_NAMES, run_scoring_model
from ..util.parquet_tables import read_table
from ..util.paths import cleaned_dir
from .config import METRIC_SPECS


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


def run(args: argparse.Namespace) -> dict[str, object]:
    source = cleaned_dir()
    paths = run_scoring_model(
        percentile_decimals=args.percentile_decimals,
        strict=args.strict,
        cleaned_base_dir=source,
    )
    raw_metrics = read_table("business_model", "carrier_year_raw_metrics", base_dir=source)
    scores = {
        name: read_table(path.parent.name, path.stem, base_dir=path.parent.parent)
        for name, path in paths.items()
    }
    carrier_scores = scores["carrier_spectrum_scores"]
    output = args.output_dir.expanduser()
    output.mkdir(parents=True, exist_ok=True)
    coverage = _coverage(raw_metrics)
    definitions = _metric_definitions()

    raw_metrics.to_csv(output / "carrier_year_raw_metrics.csv", index=False)
    scores["metric_scores"].to_csv(output / "carrier_year_metric_scores.csv", index=False)
    scores["carrier_year_index_scores"].to_csv(
        output / "carrier_year_index_scores.csv", index=False
    )
    carrier_scores.to_csv(output / "carrier_spectrum_scores.csv", index=False)
    coverage.to_csv(output / "metric_coverage.csv", index=False)
    definitions.to_csv(output / "metric_definitions.csv", index=False)

    score_summary = carrier_scores[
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
    score_summary.to_csv(output / "spectrum_summary.csv", index=False)

    diagnostics: dict[str, object] = {
        "method": "Lohmann and Koo (2013) six-index airline business-model spectrum",
        "normalization": (
            "Legacy Excel PERCENTRANK across all observed carrier-years for each metric; "
            "metric ranks averaged within six equally weighted indices; index scores averaged "
            "to form the spectrum score."
        ),
        "spectrum": {"lcc": 0, "fsnc": 1},
        "scope": "Scheduled domestic passenger service (T-100 class F)",
        "strict": args.strict,
        "carrier_years": len(raw_metrics),
        "carriers": int(raw_metrics["carrier"].nunique()),
        "complete_carrier_scores": int(carrier_scores["score_complete"].sum()),
    }
    with (output / "diagnostics.json").open("w", encoding="utf-8") as stream:
        json.dump(diagnostics, stream, indent=2)
        stream.write("\n")
    return diagnostics


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Score carriers on Lohmann and Koo's airline business-model spectrum, from "
            "LCC-like (0) to FSNC-like (1), using the cleaned carrier-year measures."
        )
    )
    parser.add_argument("--percentile-decimals", type=int, default=3)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Leave the overall score blank unless all 20 measures are present.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output/business_model_spectrum"),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    diagnostics = run(args)
    print(
        "Scoring complete: "
        f"{diagnostics['carrier_years']} carrier-years and {diagnostics['carriers']} carriers. "
        f"Outputs: {args.output_dir.expanduser()}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
