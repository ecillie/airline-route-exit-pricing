"""Build selected-route cells and estimate thesis-style diagnostics."""

from collections.abc import Iterable
from typing import Protocol, cast, runtime_checkable

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf


@runtime_checkable
class EventCellRow(Protocol):
    stack_id: str
    quarter: str
    event_time: int
    is_treated_market: int


def selected_control_rows(
    chosen: pd.DataFrame, censoring: pd.DataFrame
) -> dict[str, pd.DataFrame]:
    joined = chosen.merge(
        censoring[["stack_id", "control_market", "first_censored_event_time"]],
        left_on=["stack_id", "market"],
        right_on=["stack_id", "control_market"],
        validate="one_to_one",
    )
    return {str(stack): group for stack, group in joined.groupby("stack_id")}


def surviving_controls(
    controls: pd.DataFrame, event_time: int
) -> tuple[list[str], np.ndarray]:
    selected = controls.loc[controls["first_censored_event_time"].gt(event_time)]
    markets = selected["market"].astype(str).tolist()
    weights = selected["match_weight"].to_numpy(dtype=float)
    return markets, weights / weights.sum()


def build_fare_analysis_cells(
    complete_fare: pd.DataFrame,
    chosen: pd.DataFrame,
    censoring: pd.DataFrame,
    pairs: pd.DataFrame,
    market_panel: pd.DataFrame,
) -> pd.DataFrame:
    controls = selected_control_rows(chosen, censoring)
    events = pairs.drop_duplicates("stack_id").set_index("stack_id")
    markets = market_panel.set_index(["market", "quarter"])
    fare = complete_fare.set_index(
        ["stack_id", "quarter", "event_time", "is_treated_market"]
    )["log_average_fare"]
    rows: list[dict[str, object]] = []
    for stack, quarter, event_time in fare.index.droplevel(3).unique():
        treated_market = str(events.loc[stack, "treated_market"])
        selected_markets, weights = surviving_controls(
            controls[str(stack)], int(event_time)
        )
        treated = markets.loc[(treated_market, quarter)]
        comparison = markets.loc[
            pd.MultiIndex.from_product([selected_markets, [quarter]])
        ]
        treated_fare = float(fare.loc[(stack, quarter, event_time, 1)])
        control_fare = float(fare.loc[(stack, quarter, event_time, 0)])
        rows.append(
            {
                "stack_id": str(stack),
                "quarter": str(quarter),
                "event_time": int(event_time),
                "post": int(event_time >= 0),
                "treated_market": treated_market,
                "control_markets": "|".join(selected_markets),
                "treated_log_fare": treated_fare,
                "control_log_fare": control_fare,
                "fare_difference": treated_fare - control_fare,
                "passenger_difference": float(
                    np.log1p(treated["t100_passengers"])
                    - np.average(
                        np.log1p(comparison["t100_passengers"].to_numpy()),
                        weights=weights,
                    )
                ),
                "seat_difference": float(
                    np.log1p(treated["seats"])
                    - np.average(
                        np.log1p(comparison["seats"].to_numpy()),
                        weights=weights,
                    )
                ),
            }
        )
    return pd.DataFrame(rows)


def estimate_buildup(cells: pd.DataFrame, *, drop_event: bool) -> pd.DataFrame:
    sample = cells.loc[cells["event_time"].ne(0)].copy() if drop_event else cells.copy()
    sample = sample.dropna(
        subset=["fare_difference", "passenger_difference", "seat_difference"]
    )
    sample["post"] = sample["event_time"].ge(1 if drop_event else 0).astype(int)
    formulas = (
        ("pooled", "fare_difference ~ post"),
        ("stack_fe", "fare_difference ~ post + C(stack_id)"),
        ("stack_calendar_fe", "fare_difference ~ post + C(stack_id) + C(quarter)"),
        (
            "stack_calendar_fe_passengers_seats",
            "fare_difference ~ post + passenger_difference + seat_difference"
            " + C(stack_id) + C(quarter)",
        ),
    )
    rows: list[dict[str, object]] = []
    groups = pd.factorize(sample["stack_id"])[0]
    for specification, formula in formulas:
        result = smf.ols(formula, data=sample).fit(
            cov_type="cluster",
            cov_kwds={"groups": groups, "use_correction": True},
        )
        confidence = result.conf_int().loc["post"]
        rows.append(
            {
                "specification": specification,
                "event_quarter_dropped": drop_event,
                "coefficient": float(result.params["post"]),
                "standard_error": float(result.bse["post"]),
                "p_value": float(result.pvalues["post"]),
                "ci_lower": float(confidence.iloc[0]),
                "ci_upper": float(confidence.iloc[1]),
                "matched_cells": int(result.nobs),
                "treated_events": int(sample["stack_id"].nunique()),
                "r_squared": float(result.rsquared),
            }
        )
    return pd.DataFrame(rows)


def build_fare_trends(cells: pd.DataFrame) -> pd.DataFrame:
    reference = cells.loc[cells["event_time"].eq(-1)].set_index("stack_id")
    normalized = cells.copy()
    for source in ("treated_log_fare", "control_log_fare"):
        normalized[f"{source}_relative_to_m1"] = normalized[source] - normalized[
            "stack_id"
        ].map(reference[source])
    return normalized.groupby("event_time", as_index=False).agg(
        treated_events=("stack_id", "nunique"),
        treated_mean_log_fare=("treated_log_fare", "mean"),
        weighted_control_mean_log_fare=("control_log_fare", "mean"),
        treated_change_from_m1=("treated_log_fare_relative_to_m1", "mean"),
        control_change_from_m1=("control_log_fare_relative_to_m1", "mean"),
    )


def build_airport_demand_cells(
    complete_passengers: pd.DataFrame,
    chosen: pd.DataFrame,
    censoring: pd.DataFrame,
    pairs: pd.DataFrame,
    market_panel: pd.DataFrame,
) -> pd.DataFrame:
    controls = selected_control_rows(chosen, censoring)
    events = pairs.drop_duplicates("stack_id").set_index("stack_id")
    panel = market_panel.copy()
    panel["t100_passengers"] = pd.to_numeric(panel["t100_passengers"])
    endpoints = pd.concat(
        [
            panel[["airport_1", "quarter", "t100_passengers"]].rename(
                columns={"airport_1": "airport"}
            ),
            panel[["airport_2", "quarter", "t100_passengers"]].rename(
                columns={"airport_2": "airport"}
            ),
        ],
        ignore_index=True,
    )
    airport_totals = endpoints.groupby(["airport", "quarter"])["t100_passengers"].sum()
    national = panel.groupby("quarter")["t100_passengers"].sum()
    markets = panel.set_index(["market", "quarter"])
    treated_cells = complete_passengers.loc[
        complete_passengers["is_treated_market"].eq(1)
    ]
    rows: list[dict[str, object]] = []
    for cell in cast(Iterable[EventCellRow], treated_cells.itertuples(index=False)):
        treated_market = str(events.loc[cell.stack_id, "treated_market"])
        selected_markets, weights = surviving_controls(
            controls[cell.stack_id], cell.event_time
        )
        all_markets = [treated_market, *selected_markets]
        demand: list[float] = []
        adjacent: list[float] = []
        for market in all_markets:
            market_row = markets.loc[(market, cell.quarter)]
            endpoint_total = sum(
                float(airport_totals.loc[(market_row[airport], cell.quarter)])
                for airport in ("airport_1", "airport_2")
            )
            demand.append(endpoint_total)
            adjacent.append(
                max(endpoint_total - 2 * float(market_row["t100_passengers"]), 0)
            )
        rows.append(
            {
                "stack_id": cell.stack_id,
                "quarter": cell.quarter,
                "event_time": cell.event_time,
                "treated_airport_passengers": demand[0],
                "control_airport_passengers": float(
                    np.average(demand[1:], weights=weights)
                ),
                "national_passengers": float(national.loc[cell.quarter]),
                "treated_adjacent_passengers": adjacent[0],
                "control_adjacent_passengers": float(
                    np.average(adjacent[1:], weights=weights)
                ),
            }
        )
    return pd.DataFrame(rows)


def summarize_airport_trends(cells: pd.DataFrame) -> pd.DataFrame:
    reference = cells.loc[cells["event_time"].eq(-1)].set_index("stack_id")
    indexed = cells.copy()
    measures = (
        "treated_airport_passengers",
        "control_airport_passengers",
        "national_passengers",
        "treated_adjacent_passengers",
        "control_adjacent_passengers",
    )
    for measure in measures:
        indexed[f"{measure}_index"] = (
            100 * indexed[measure] / indexed["stack_id"].map(reference[measure])
        )
    summary = indexed.groupby("event_time").agg(
        treated_events=("stack_id", "nunique"),
        **{f"{measure}_index": (f"{measure}_index", "mean") for measure in measures},
    )
    return summary.reset_index()


def estimate_adjacent_post_effect(cells: pd.DataFrame) -> pd.DataFrame:
    data = cells.copy()
    data["adjacent_difference"] = np.log1p(
        data["treated_adjacent_passengers"]
    ) - np.log1p(data["control_adjacent_passengers"])
    data["post"] = data["event_time"].ge(0).astype(int)
    result = smf.ols(
        "adjacent_difference ~ post + C(stack_id) + C(quarter)", data=data
    ).fit(
        cov_type="cluster",
        cov_kwds={
            "groups": pd.factorize(data["stack_id"])[0],
            "use_correction": True,
        },
    )
    confidence = result.conf_int().loc["post"]
    return pd.DataFrame(
        [
            {
                "coefficient": float(result.params["post"]),
                "standard_error": float(result.bse["post"]),
                "ci_lower": float(confidence.iloc[0]),
                "ci_upper": float(confidence.iloc[1]),
                "matched_cells": int(result.nobs),
                "treated_events": int(data["stack_id"].nunique()),
            }
        ]
    )
