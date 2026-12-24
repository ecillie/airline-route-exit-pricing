"""Write the matched controls and stacked panel found in the exits run's tables."""

import json
from pathlib import Path

from ....util.parquet_tables import read_table, write_table
from ....util.paths import models_dir
from ..domain import ExitRules
from ..run import DEFAULT_EXIT_RULES
from .control_matching import (
    MatchSettings,
    ProspectiveMatchSettings,
    balance_diagnostics,
    build_stacked_panel,
    matching_summary,
    select_risk_set_controls,
)

_TOPIC = "ulcc"
_EXITS_COMMAND = "uv run airline-research model --only ulcc_exits"


def run_ulcc_matching(
    *,
    rules: ExitRules = DEFAULT_EXIT_RULES,
    settings: MatchSettings = ProspectiveMatchSettings(  # noqa: B008 -- frozen, safe to share
        balance_tolerance=None, max_control_reuse=None
    ),
    base_dir: Path | None = None,
) -> dict[str, Path]:
    """Write the pair, audit, feature, balance and stacked-panel tables and the diagnostics.

    Return their paths by name. The exits run's tables are read under ``base_dir``, which
    defaults to ``models_dir()``, and the results replace any earlier ones there. A missing
    input table raises ``FileNotFoundError``, and settings the matching rejects raise
    ``ValueError``; neither writes anything.
    """
    source = models_dir() if base_dir is None else base_dir
    names = ("carrier_market_quarters", "market_quarter_panel", "exit_events")
    for name in names:
        path = source / _TOPIC / f"{name}.parquet"
        if not path.is_file():
            raise FileNotFoundError(
                f"Exits table {path} is missing; run the exits stage first with `{_EXITS_COMMAND}`."
            )
    carrier_market, panel, events = (read_table(_TOPIC, name, base_dir=source) for name in names)

    pairs, features, audit = select_risk_set_controls(
        carrier_market, panel, events, rules, settings
    )
    stacked = build_stacked_panel(panel, pairs, settings)
    balance = balance_diagnostics(features)
    summary = json.dumps(
        matching_summary(pairs, stacked, balance, audit, rules, settings),
        indent=2,
        sort_keys=True,
    )

    tables = {
        "matched_control_pairs": pairs,
        "matching_audit": audit,
        "matching_features": features,
        "covariate_balance": balance,
        # The panel is sorted after stacking; its row labels carry no information.
        "stacked_event_study_panel": stacked.reset_index(drop=True),
    }
    paths = {
        name: write_table(frame, _TOPIC, name, base_dir=source) for name, frame in tables.items()
    }
    paths["diagnostics"] = source / _TOPIC / "matching_diagnostics.json"
    paths["diagnostics"].write_text(summary + "\n", encoding="utf-8")
    return paths
