"""Command-line orchestration and output for spectrum scoring."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from ..models.business_model import run_scoring_model
from ..util.parquet_tables import read_table
from ..util.paths import cleaned_dir, outputs_dir
from ..visualizations.scoring import OUTPUT_FOLDER, WORKBOOK_NAME, write_scoring_workbook


def run(args: argparse.Namespace) -> dict[str, object]:
    source = cleaned_dir()
    paths = run_scoring_model(
        percentile_decimals=args.percentile_decimals,
        strict=args.strict,
        cleaned_base_dir=source,
    )
    output = args.output_dir.expanduser()
    write_scoring_workbook(
        output / WORKBOOK_NAME,
        cleaned_base_dir=source,
        models_base_dir=paths["carrier_spectrum_scores"].parent.parent,
    )
    raw_metrics = read_table("business_model", "carrier_year_raw_metrics", base_dir=source)
    scores_path = paths["carrier_spectrum_scores"]
    carrier_scores = read_table(
        scores_path.parent.name, scores_path.stem, base_dir=scores_path.parent.parent
    )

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
        default=outputs_dir() / OUTPUT_FOLDER,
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
