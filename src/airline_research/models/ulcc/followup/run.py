"""Write the weighted controls and censored outcome cells for the matching run's events."""

import json
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from ....util.parquet_tables import read_table, write_table
from ....util.paths import models_dir
from ..event_study import EventStudySettings, estimate_drop_event_period, estimate_event_study
from .censoring import build_followup_cells, summarize_event_time_cells
from .domain import FollowupSettings
from .weighting import select_followup_controls

_TOPIC = "ulcc"
_OUTPUT_TOPIC = "ulcc/followup"
_EXITS_COMMAND = "uv run python expand_ulcc_dataset.py"
_MATCHING_COMMAND = (
    "uv run python match_ulcc_controls.py --prospective-controls "
    "--disable-global-balance --allow-unlimited-control-reuse"
)
# Each input table with the stage that writes it, earliest stage first.
_INPUTS = (
    ("carrier_market_quarters", "Exits", "exits", _EXITS_COMMAND),
    ("market_quarter_panel", "Exits", "exits", _EXITS_COMMAND),
    ("matching_features", "Matching", "matching", _MATCHING_COMMAND),
    ("matched_control_pairs", "Matching", "matching", _MATCHING_COMMAND),
)
_SCREENED_FEATURES = (
    "log_pre_passengers",
    "log_pre_departures",
    "pre_log_fare_level",
    "fare_change_m4_m3",
    "fare_change_m3_m2",
    "fare_change_m2_m1",
)


def run_ulcc_followup(
    *,
    settings: FollowupSettings = FollowupSettings(),  # noqa: B008 -- frozen, safe to share
    base_dir: Path | None = None,
) -> dict[str, Path]:
    """Write the control, balance, censoring, cell and estimate tables and the diagnostics.

    Return their paths by name. The exits and matching runs' tables are read under
    ``base_dir``, which defaults to ``models_dir()``, and the results replace any earlier
    ones there. A missing input table or matching diagnostics file raises
    ``FileNotFoundError``. Settings out of range, or a last match without prospective
    controls, raise ``ValueError``. None of these writes anything.
    """
    _check_settings(settings)
    source = models_dir() if base_dir is None else base_dir
    for name, label, stage, command in _INPUTS:
        path = source / _TOPIC / f"{name}.parquet"
        if not path.is_file():
            raise FileNotFoundError(
                f"{label} table {path} is missing; run the {stage} stage first with `{command}`."
            )
    prospective = used_prospective_controls(source)
    if prospective is None:
        raise FileNotFoundError(
            f"Matching diagnostics in {source / _TOPIC} are missing; "
            f"run the matching stage first with `{_MATCHING_COMMAND}`."
        )
    if not prospective:
        raise ValueError(
            f"The last match in {source / _TOPIC} did not use prospective controls; "
            f"run the matching stage again with `{_MATCHING_COMMAND}`."
        )
    carrier_market, market_panel, features, pairs = (
        read_table(_TOPIC, name, base_dir=source) for name, *_ in _INPUTS
    )
    # The follow-up matches quarters as "2019Q1" strings; these two tables store periods.
    carrier_market = carrier_market[["market", "carrier", "quarter", "active"]].astype(
        {"quarter": str}
    )
    market_panel = market_panel[
        ["market", "quarter", "average_fare", "t100_passengers", "departures"]
    ].astype({"quarter": str})

    chosen, balance = select_followup_controls(features, pairs, settings)
    pseudo, audit, censoring = build_followup_cells(
        chosen, pairs, carrier_market, market_panel, settings
    )
    coefficients: list[pd.DataFrame] = []
    leads: list[pd.DataFrame] = []
    post_effects: list[pd.DataFrame] = []
    for outcome, panel in pseudo.items():
        coefficient, lead, _ = estimate_event_study(panel, outcome, EventStudySettings())
        coefficients.append(coefficient)
        leads.append(lead)
        post_effects.append(estimate_drop_event_period(panel, outcome, EventStudySettings()))
    summary = json.dumps(_diagnostics(chosen, balance, settings), indent=2, sort_keys=True)

    tables = {
        "preselected_controls": chosen,
        "covariate_balance": balance,
        "control_censoring": censoring,
        "cell_audit": audit,
        "event_time_counts": summarize_event_time_cells(audit),
        "event_study_coefficients": pd.concat(coefficients, ignore_index=True),
        "parallel_trends_joint_tests": pd.concat(leads, ignore_index=True),
        "drop_event_period_comparison": pd.concat(post_effects, ignore_index=True),
        **{f"complete_cells_{outcome}": panel for outcome, panel in pseudo.items()},
    }
    paths = {
        name: write_table(frame, _OUTPUT_TOPIC, name, base_dir=source)
        for name, frame in tables.items()
    }
    paths["diagnostics"] = source / _OUTPUT_TOPIC / "diagnostics.json"
    paths["diagnostics"].write_text(summary + "\n", encoding="utf-8")
    return paths


def used_prospective_controls(base_dir: Path) -> bool | None:
    """Return whether the last match under ``base_dir`` used prospective controls.

    Return ``None`` when the matching run's diagnostics file is absent.
    """
    path = base_dir / _TOPIC / "matching_diagnostics.json"
    if not path.is_file():
        return None
    settings = json.loads(path.read_text(encoding="utf-8"))["match_settings"]
    # Only a prospective match records the setting.
    return settings.get("prospective_controls", False)


def _check_settings(settings: FollowupSettings) -> None:
    if settings.candidate_count < settings.control_count or settings.control_count < 1:
        raise ValueError("Candidate count must be at least the positive control count.")
    if settings.censor_after_inactive_quarters not in {1, 2}:
        raise ValueError("Censoring requires one or two consecutive inactive quarters.")
    penalties = (
        settings.distance_penalty,
        settings.concentration_penalty,
        settings.running_penalty,
    )
    if min(penalties) < 0:
        raise ValueError("Weight penalties must be nonnegative.")


def _diagnostics(
    chosen: pd.DataFrame, balance: pd.DataFrame, settings: FollowupSettings
) -> dict[str, object]:
    screened = balance["feature"].isin(_SCREENED_FEATURES)
    return {
        "options": asdict(settings),
        "selected_events": int(chosen["stack_id"].nunique()),
        "control_assignments": int(len(chosen)),
        "unique_control_markets": int(chosen["market"].nunique()),
        "maximum_control_reuse": int(chosen["market"].value_counts().max()),
        "mean_match_distance": float(chosen["match_distance"].mean()),
        "maximum_match_distance": float(chosen["match_distance"].max()),
        "maximum_absolute_screened_smd": float(
            balance.loc[screened, "abs_smd_after_matching"].max()
        ),
        "maximum_absolute_smd": float(balance["abs_smd_after_matching"].max()),
    }
