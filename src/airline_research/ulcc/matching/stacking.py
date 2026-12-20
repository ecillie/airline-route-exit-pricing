"""Assemble balanced treated and control event windows."""

from typing import cast

import pandas as pd

from .quarters import as_quarters


def assemble_stacked_panel(
    panel: pd.DataFrame,
    pairs: pd.DataFrame,
    *,
    allow_incomplete: bool = False,
) -> pd.DataFrame:
    panel = as_quarters(panel)
    stacks: list[pd.DataFrame] = []
    for stack_id, group in pairs.groupby("stack_id", observed=True, sort=False):
        first = group.iloc[0]
        cohort = cast(pd.Period, pd.Period(first["treatment_cohort"], freq="Q"))
        market_weights = {first["treated_market"]: 1.0}
        market_weights.update(group.set_index("control_market")["control_weight"])
        pre_length = int(first["event_window_pre_quarters"])
        post_length = int(first["event_window_post_quarters"])
        start = cohort - pre_length
        end = cohort + post_length
        stack = panel.loc[
            panel["market"].isin(market_weights) & panel["quarter"].between(start, end)
        ].copy()
        stack["stack_id"] = stack_id
        stack["stack_cohort"] = str(cohort)
        stack["stack_exiting_carrier"] = first["exiting_carrier"]
        stack["stack_treated_market"] = first["treated_market"]
        stack["event_window_pre_quarters"] = pre_length
        stack["event_window_post_quarters"] = post_length
        stack["event_window_total_quarters"] = pre_length + 1 + post_length
        stack["is_treated_market"] = (
            stack["market"].eq(first["treated_market"]).astype(int)
        )
        stack["event_time"] = stack["quarter"].astype("int64") - cohort.ordinal
        stack["stack_post"] = stack["event_time"].ge(0).astype(int)
        stack["treated_post"] = stack["is_treated_market"] * stack["stack_post"]
        stack["comparison_weight"] = stack["market"].map(market_weights)
        stacks.append(stack)
    if not stacks:
        return pd.DataFrame()
    result = pd.concat(stacks, ignore_index=True).sort_values(
        ["stack_id", "is_treated_market", "market", "quarter"],
        ascending=[True, False, True, True],
    )
    expected = 9
    counts = result.groupby(["stack_id", "market"], observed=True)["quarter"].nunique()
    if not allow_incomplete and not counts.eq(expected).all():
        raise ValueError(
            "Stacked panel is not balanced: every treated/control market must "
            "contain all nine consecutive event-window quarters."
        )
    result["event_window_is_complete"] = (
        result.set_index(["stack_id", "market"]).index.map(counts) == expected
    ).astype(int)
    return result
