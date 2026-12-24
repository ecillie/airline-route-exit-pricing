import argparse
from collections.abc import Sequence
from pathlib import Path

from ..cleaning.flights import MERGE_KEYS as MERGE_KEYS
from ..cleaning.flights import build_db1b_route_quarters as build_db1b_route_quarters
from ..cleaning.flights import build_ontime_route_quarters as build_ontime_route_quarters
from ..cleaning.flights import build_t100_route_quarters as build_t100_route_quarters
from ..cleaning.flights import flight_pipeline
from .commands.domain import (
    FlightBuildOptions,
    default_combined_output_path,
    default_raw_data_dir,
)
from .commands.use_cases import (
    FlightBuildDependencies,
    run_flight_build,
)

PROJECT_ROOT = Path(__file__).absolute().parents[3]
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "outputs" / "combined_flight_data.xlsx"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build the combined flight panel")
    parser.add_argument("--raw-data-dir", type=Path, default=default_raw_data_dir())
    parser.add_argument(
        "--output-path",
        type=Path,
        default=default_combined_output_path(),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    options = FlightBuildOptions(
        raw_data_dir=args.raw_data_dir,
        output_path=args.output_path,
    )
    run_flight_build(options, FlightBuildDependencies(build=flight_pipeline))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
