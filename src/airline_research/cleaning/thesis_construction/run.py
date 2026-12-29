"""Write the thesis table and the quarterly passenger totals."""

from pathlib import Path

import pandas as pd

from ...ingestion.gdp import read_gdp
from ...ingestion.jet_fuel import read_jet_fuel
from ...util.paths import raw_dir
from ..output import write_table
from .join import build_joined_rows
from .variables import add_variables, national_totals, passenger_totals, quarterly_macro

_TOPIC = "thesis_construction"


def run_thesis_construction(
    *, raw_folder: Path | None = None, base_dir: Path | None = None
) -> dict[str, Path]:
    """Write the two thesis tables and return their paths by name.

    The sources ``db1b``, ``t100_mark``, ``gdp`` and ``jet_fuel`` are read under
    ``raw_folder``, which defaults to ``raw_dir()``, and the tables are written under
    ``base_dir``, which defaults to ``cleaned_dir()``. An absent source, or a missing GDP or
    fuel quarter, raises ``ValueError`` and writes nothing.
    """
    raw = raw_dir() if raw_folder is None else raw_folder
    # Before DB1B, so that a gap in the small series fails without reading the large one.
    macro = quarterly_macro(read_gdp(raw / "gdp"), read_jet_fuel(raw / "jet_fuel"))
    national: list[pd.DataFrame] = []
    joined = build_joined_rows(
        raw, on_traffic=lambda traffic: national.append(national_totals(traffic))
    )
    rows = add_variables(joined, macro)
    tables = {
        "route_carrier_quarters": rows,
        "passengers_by_quarter": passenger_totals(rows, national[0]),
    }
    return {
        name: write_table(frame, _TOPIC, name, base_dir=base_dir) for name, frame in tables.items()
    }
