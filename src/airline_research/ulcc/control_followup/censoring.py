"""Censor later ULCC exits and form complete matched outcome cells."""

from collections.abc import Iterable
from typing import Protocol, cast, runtime_checkable

import numpy as np
import pandas as pd

from .domain import CensorMode, FollowupOptions


@runtime_checkable
class SelectedControlRow(Protocol):
    market: str
    match_weight: float


def first_inactive_quarter(
    active: set[tuple[str, str, str]],
    market: str,
    carrier: str,
    cohort: pd.Period,
    consecutive_quarters: int,
) -> int:
    observed = [
        (market, carrier, str(cohort + event_time)) in active for event_time in range(5)
    ]
    starts = [
        event_time
        for event_time in range(6 - consecutive_quarters)
        if not any(observed[event_time : event_time + consecutive_quarters])
    ]
    return min(starts, default=5)


def transform_outcome(value: float, outcome: str) -> float:
    if outcome == "log_average_fare":
        return float(np.log(value))
    return float(np.log1p(value))


def build_followup_cells(
    chosen: pd.DataFrame,
    pairs: pd.DataFrame,
    carrier_market: pd.DataFrame,
    market_panel: pd.DataFrame,
    options: FollowupOptions,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, pd.DataFrame]:
    active = set(
        carrier_market.loc[
            carrier_market["active"], ["market", "carrier", "quarter"]
        ].itertuples(index=False, name=None)
    )
    markets = market_panel.set_index(["market", "quarter"]).to_dict("index")
    metadata = (
        pairs[["stack_id", "treated_market", "treatment_cohort", "exiting_carrier"]]
        .drop_duplicates()
        .set_index("stack_id")
    )
    outcomes = {
        "log_average_fare": "average_fare",
        "log1p_t100_passengers": "t100_passengers",
        "log1p_departures": "departures",
    }
    pseudo_rows: dict[str, list[dict[str, object]]] = {
        outcome: [] for outcome in outcomes
    }
    audits: list[dict[str, object]] = []
    censor_rows: list[dict[str, object]] = []
    for stack, selected in chosen.groupby("stack_id", sort=False):
        event = metadata.loc[stack]
        cohort = cast(pd.Period, pd.Period(event["treatment_cohort"], freq="Q"))
        controls: list[tuple[str, float, int]] = []
        for row in cast(Iterable[SelectedControlRow], selected.itertuples(index=False)):
            censor_time = first_inactive_quarter(
                active,
                row.market,
                event["exiting_carrier"],
                cohort,
                options.censor_after_inactive_quarters,
            )
            controls.append((row.market, float(row.match_weight), censor_time))
            censor_rows.append(
                {
                    "stack_id": stack,
                    "control_market": row.market,
                    "pretreatment_weight": float(row.match_weight),
                    "first_censored_event_time": censor_time,
                }
            )
        control_cluster = "|".join(sorted(market for market, _, _ in controls))
        for event_time in range(-4, 5):
            quarter = str(cohort + event_time)
            surviving = [
                (market, weight)
                for market, weight, first_censored in controls
                if event_time < first_censored
            ]
            permitted = bool(surviving) and (
                options.censor_mode == CensorMode.RENORMALIZED
                or len(surviving) == len(controls)
            )
            treated = markets.get((event["treated_market"], quarter))
            control_rows = [markets.get((market, quarter)) for market, _ in surviving]
            for outcome, source in outcomes.items():
                source_available = treated is not None and pd.notna(treated[source])
                control_available = all(
                    row is not None and pd.notna(row[source]) for row in control_rows
                )
                complete = permitted and source_available and control_available
                audits.append(
                    {
                        "stack_id": stack,
                        "event_time": event_time,
                        "outcome": outcome,
                        "source_available": bool(source_available),
                        "complete": bool(complete),
                        "selected_controls": len(controls),
                        "surviving_controls": len(surviving),
                        "surviving_control_markets": "|".join(
                            market for market, _ in surviving
                        ),
                        "usable_controls": len(surviving) if complete else 0,
                        "usable_control_markets": (
                            "|".join(market for market, _ in surviving)
                            if complete
                            else ""
                        ),
                    }
                )
                if not complete:
                    continue
                if treated is None:
                    raise RuntimeError("Complete cell has no treated market outcome.")
                observed_controls = [row for row in control_rows if row is not None]
                weights = np.array([weight for _, weight in surviving])
                weights /= weights.sum()
                comparison = float(
                    np.average(
                        [
                            transform_outcome(row[source], outcome)
                            for row in observed_controls
                        ],
                        weights=weights,
                    )
                )
                treated_value = transform_outcome(treated[source], outcome)
                for market, treated_flag, value in (
                    (event["treated_market"], 1, treated_value),
                    (control_cluster, 0, comparison),
                ):
                    pseudo_rows[outcome].append(
                        {
                            "stack_id": stack,
                            "market": market,
                            "quarter": pd.Period(quarter, freq="Q"),
                            "event_time": event_time,
                            "is_treated_market": treated_flag,
                            "comparison_weight": 1.0,
                            outcome: value,
                        }
                    )
    pseudo = {outcome: pd.DataFrame(rows) for outcome, rows in pseudo_rows.items()}
    return pseudo, pd.DataFrame(audits), pd.DataFrame(censor_rows)


def count_unique_markets(series: pd.Series) -> int:
    return len(
        {market for value in series for market in str(value).split("|") if market}
    )


def summarize_event_time_cells(audit: pd.DataFrame) -> pd.DataFrame:
    return (
        audit.groupby(["outcome", "event_time"], observed=True)
        .agg(
            selected_events=("stack_id", "nunique"),
            source_available_events=("source_available", "sum"),
            complete_cells=("complete", "sum"),
            surviving_control_assignments=("surviving_controls", "sum"),
            unique_surviving_control_markets=(
                "surviving_control_markets",
                count_unique_markets,
            ),
            usable_control_assignments=("usable_controls", "sum"),
            unique_usable_control_markets=(
                "usable_control_markets",
                count_unique_markets,
            ),
        )
        .reset_index()
    )
