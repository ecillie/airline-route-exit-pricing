"""Run thesis-style checks on the fixed selected ULCC comparison."""

import argparse
from collections.abc import Sequence

from ...models.ulcc.thesis_adaptation import run_ulcc_thesis_adaptation
from ...util.parquet_tables import read_table


def build_parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        description="Run thesis checks on fixed prospective ULCC controls."
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    try:
        paths = run_ulcc_thesis_adaptation()
    except (FileNotFoundError, ValueError) as error:
        parser.error(str(error))
    base_dir = paths["fare_analysis_cells"].parents[2]
    chosen = read_table("ulcc/followup", "preselected_controls", base_dir=base_dir)
    fare_cells, airport_cells = (
        read_table("ulcc/thesis_adaptation", name, base_dir=base_dir)
        for name in ("fare_analysis_cells", "airport_demand_cells")
    )
    print(
        f"Selected {chosen['stack_id'].nunique()} exits, "
        f"{chosen['market'].nunique()} distinct controls, "
        f"{len(fare_cells)} fare cells, {len(airport_cells)} demand cells."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
