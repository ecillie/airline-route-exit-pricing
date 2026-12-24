"""Write thesis-style checks on the follow-up run's selected controls."""

from pathlib import Path

import pandas as pd

from ....util.parquet_tables import read_table, write_table
from ....util.paths import models_dir
from ..event_study import EventStudySettings, estimate_event_study
from .estimates import (
    build_airport_demand_cells,
    build_fare_analysis_cells,
    build_fare_trends,
    estimate_adjacent_post_effect,
    estimate_buildup,
    summarize_airport_trends,
)

_TOPIC = "ulcc"
_FOLLOWUP_TOPIC = "ulcc/followup"
_OUTPUT_TOPIC = "ulcc/thesis_adaptation"
_SELECTED_EXITS = 87
_FARE_CELLS = 741
_EXITS = ("Exits", "exits", "uv run airline-research model --only ulcc_exits")
_MATCHING = ("Matching", "matching", "uv run airline-research model --only ulcc_matching")
_FOLLOWUP = (
    "Follow-up",
    "follow-up",
    "uv run airline-research model --only ulcc_followup",
)
# Each input table with the stage that writes it, earliest stage first.
_INPUTS = (
    (_TOPIC, "market_quarter_panel", _EXITS),
    (_TOPIC, "matched_control_pairs", _MATCHING),
    (_FOLLOWUP_TOPIC, "preselected_controls", _FOLLOWUP),
    (_FOLLOWUP_TOPIC, "control_censoring", _FOLLOWUP),
    (_FOLLOWUP_TOPIC, "cell_audit", _FOLLOWUP),
    (_FOLLOWUP_TOPIC, "complete_cells_log_average_fare", _FOLLOWUP),
    (_FOLLOWUP_TOPIC, "complete_cells_log1p_t100_passengers", _FOLLOWUP),
    (_FOLLOWUP_TOPIC, "event_time_counts", _FOLLOWUP),
)


def run_ulcc_thesis_adaptation(*, base_dir: Path | None = None) -> dict[str, Path]:
    """Write the fare, buildup, airport demand and event-time tables.

    Return their paths by name. The exits, matching and follow-up runs' tables are read
    under ``base_dir``, which defaults to ``models_dir()``, and the results replace any
    earlier ones there. A missing input table raises ``FileNotFoundError``, and a selected
    sample other than the one the thesis fixes raises ``ValueError``; neither writes
    anything.
    """
    source = models_dir() if base_dir is None else base_dir
    for topic, name, (label, stage, command) in _INPUTS:
        path = source / topic / f"{name}.parquet"
        if not path.is_file():
            raise FileNotFoundError(
                f"{label} table {path} is missing; run the {stage} stage first with `{command}`."
            )
    market_panel, pairs, chosen, censoring, audit, fare_panel, passenger_panel, event_counts = (
        read_table(topic, name, base_dir=source) for topic, name, _ in _INPUTS
    )
    # The checks match quarters as "2019Q1" strings; these three tables store periods.
    market_panel = market_panel[
        ["market", "airport_1", "airport_2", "quarter", "t100_passengers", "seats"]
    ].astype({"quarter": str})
    fare_panel = fare_panel.astype({"quarter": str})
    passenger_panel = passenger_panel.astype({"quarter": str})

    if chosen["stack_id"].nunique() != _SELECTED_EXITS:
        raise ValueError(f"The follow-up tables do not contain {_SELECTED_EXITS} exits.")
    if len(fare_panel) != 2 * audit.loc[audit["outcome"].eq("log_average_fare"), "complete"].sum():
        raise ValueError("Fare panel and censoring audit have different complete cells.")
    fare_cells = build_fare_analysis_cells(fare_panel, chosen, censoring, pairs, market_panel)
    if len(fare_cells) != _FARE_CELLS:
        raise ValueError(f"The selected follow-up fare sample changed from {_FARE_CELLS} cells.")
    airport_cells = build_airport_demand_cells(
        passenger_panel, chosen, censoring, pairs, market_panel
    )
    fare_event, fare_leads, _ = estimate_event_study(
        fare_panel.assign(quarter=pd.PeriodIndex(fare_panel["quarter"], freq="Q")),
        "log_average_fare",
        EventStudySettings(),
    )

    tables = {
        "fare_analysis_cells": fare_cells,
        "fare_trends": build_fare_trends(fare_cells),
        "fare_event_study": fare_event,
        "fare_joint_leads": fare_leads,
        "fare_buildup": pd.concat(
            [
                estimate_buildup(fare_cells, drop_event=False),
                estimate_buildup(fare_cells, drop_event=True),
            ],
            ignore_index=True,
        ),
        "airport_demand_cells": airport_cells,
        "airport_demand_trends": summarize_airport_trends(airport_cells),
        "adjacent_route_post_effect": estimate_adjacent_post_effect(airport_cells),
        "selected_sample_event_time_counts": event_counts,
    }
    return {
        name: write_table(frame, _OUTPUT_TOPIC, name, base_dir=source)
        for name, frame in tables.items()
    }
