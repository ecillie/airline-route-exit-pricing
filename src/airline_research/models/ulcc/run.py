"""Write the ULCC exits and analysis panel found in the cleaned ulcc tables."""

import json
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from ...cleaning.ulcc.periods import filter_quarters
from ...util.parquet_tables import read_table, write_table
from ...util.paths import cleaned_dir, models_dir
from .detection import identify_exits
from .domain import ULCC_DEFAULT, ExitRules
from .panel import aggregate_market_operations, build_analysis_panel

DEFAULT_EXIT_RULES = ExitRules(
    min_pre_quarters=4,
    min_post_quarters=5,
    min_pre_departures=12,
    min_pre_active_quarters=4,
    max_gap_quarters=0,
    require_other_service_quarters=5,
)

_TOPIC = "ulcc"
_CLEANING_COMMAND = "uv run python -m airline_research.cleaning.run_all --only ulcc"


def run_ulcc_exit_model(
    *,
    ulcc_codes: Iterable[str] = ULCC_DEFAULT,
    rules: ExitRules = DEFAULT_EXIT_RULES,
    start_quarter: str | None = None,
    end_quarter: str | None = None,
    cleaned_base_dir: Path | None = None,
    base_dir: Path | None = None,
) -> dict[str, Path]:
    """Write the carrier-market, exit-event and panel tables and the diagnostics.

    Return their paths by name. The cleaned tables are read under ``cleaned_base_dir``,
    which defaults to ``cleaned_dir()``, and the results are written under ``base_dir``,
    which defaults to ``models_dir()``. ``start_quarter`` and ``end_quarter`` are inclusive;
    ``None`` leaves that side open. A missing cleaned table raises ``FileNotFoundError``,
    and rules out of range, no fare rows in the quarter range or no ULCC service raise
    ``ValueError``; neither writes anything.
    """
    _check_rules(rules)
    codes = {code.strip().upper() for code in ulcc_codes}

    source = cleaned_dir() if cleaned_base_dir is None else cleaned_base_dir
    names = ("t100_carrier_market_quarters", "db1b_market_quarters")
    for name in names:
        path = source / _TOPIC / f"{name}.parquet"
        if not path.is_file():
            raise FileNotFoundError(
                f"Cleaned table {path} is missing; create it with `{_CLEANING_COMMAND}`."
            )
    carrier_market, fares = (
        filter_quarters(read_table(_TOPIC, name, base_dir=source), start_quarter, end_quarter)
        for name in names
    )
    if fares.empty:
        raise ValueError(
            f"No cleaned DB1B fare rows from {start_quarter or 'the first quarter'} "
            f"to {end_quarter or 'the last quarter'}."
        )

    events = identify_exits(carrier_market, codes, rules)
    panel = build_analysis_panel(aggregate_market_operations(carrier_market), fares, events)
    summary = json.dumps(_diagnostics(events, panel, rules, codes), indent=2, sort_keys=True)

    destination = models_dir() if base_dir is None else base_dir
    tables = {
        "carrier_market_quarters": carrier_market,
        "exit_events": events,
        "market_quarter_panel": panel,
    }
    paths = {
        name: write_table(frame, _TOPIC, name, base_dir=destination)
        for name, frame in tables.items()
    }
    paths["diagnostics"] = destination / _TOPIC / "diagnostics.json"
    paths["diagnostics"].write_text(summary + "\n", encoding="utf-8")
    return paths


def _check_rules(rules: ExitRules) -> None:
    if rules.min_pre_quarters < 1 or rules.min_post_quarters < 1:
        raise ValueError("Pre- and post-exit windows must each be at least 1 quarter.")
    if rules.min_pre_active_quarters > rules.min_pre_quarters:
        raise ValueError("--min-pre-active-quarters cannot exceed --min-pre-quarters.")
    if rules.min_pre_active_quarters < 0 or rules.max_gap_quarters < 0:
        raise ValueError("Active-quarter and gap thresholds cannot be negative.")
    if rules.require_other_service_quarters < 0:
        raise ValueError("--require-other-service-quarters cannot be negative.")


def _diagnostics(
    events: pd.DataFrame, panel: pd.DataFrame, rules: ExitRules, ulcc_codes: set[str]
) -> dict[str, object]:
    return {
        "panel_rows": int(len(panel)),
        "panel_markets": int(panel["market"].nunique()),
        "candidate_exit_events": int(len(events)),
        "treated_markets": int(events["market"].nunique()) if len(events) else 0,
        "exits_by_carrier": (
            events["exiting_carrier"].value_counts().sort_index().to_dict() if len(events) else {}
        ),
        "first_quarter": str(panel["quarter"].min()),
        "last_quarter": str(panel["quarter"].max()),
        "ulcc_codes": sorted(ulcc_codes),
        "exit_rules": asdict(rules),
    }
