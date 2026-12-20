"""Identify first-treated markets and eligible contemporaneous controls."""

import pandas as pd

from ..config import ExitRules


def _first_market_events(events: pd.DataFrame) -> pd.DataFrame:
    if events.empty:
        return events.copy()
    result = events.copy()
    result["cohort"] = pd.PeriodIndex(result["first_treated_quarter"], freq="Q")
    return (
        result.sort_values(["market", "cohort", "event_id"])
        .drop_duplicates("market", keep="first")
        .reset_index(drop=True)
    )


def _eligible_control_markets(
    carrier_market: pd.DataFrame,
    events: pd.DataFrame,
    *,
    carrier: str,
    cohort: pd.Period,
    pre_presence_quarters: int,
    absence_quarters: int,
    rules: ExitRules,
    prospective: bool = False,
    require_full_sample_presence: bool = False,
) -> pd.DataFrame:
    pre_start = cohort - pre_presence_quarters
    pre = carrier_market.loc[
        carrier_market["carrier"].eq(carrier)
        & carrier_market["active"]
        & carrier_market["quarter"].between(pre_start, cohort - 1)
    ]
    eligibility = pre.groupby("market", observed=True).agg(
        pre_active_quarters=("quarter", "nunique"),
        carrier_pre_departures=("departures", "sum"),
    )
    eligibility = eligibility.loc[
        eligibility["pre_active_quarters"].eq(pre_presence_quarters)
        & eligibility["carrier_pre_departures"].ge(rules.min_pre_departures)
    ].copy()
    if eligibility.empty:
        return eligibility.reset_index()

    if require_full_sample_presence:
        # The exiting ULCC must serve the control market in every quarter of
        # the observed sample, so controls never lose the matched ULCC. This
        # conditions on future service by design.
        sample_quarters = carrier_market["quarter"].nunique()
        full_presence = (
            carrier_market.loc[
                carrier_market["carrier"].eq(carrier)
                & carrier_market["active"]
                & carrier_market["market"].isin(eligibility.index)
            ]
            .groupby("market", observed=True)["quarter"]
            .nunique()
        )
        presence = full_presence.reindex(eligibility.index).fillna(0)
        eligibility = eligibility.loc[presence.eq(sample_quarters)]
        if eligibility.empty:
            return eligibility.reset_index()

    if prospective:
        if not events.empty:
            first_treatment = _first_market_events(events).set_index("market")["cohort"]
            prior_treatment = eligibility.index.map(first_treatment)
            eligibility = eligibility.loc[
                prior_treatment.isna() | (prior_treatment >= cohort)
            ]
        return eligibility.reset_index()

    post_end = cohort + absence_quarters - 1
    same_carrier_post = carrier_market.loc[
        carrier_market["carrier"].eq(carrier)
        & carrier_market["active"]
        & carrier_market["quarter"].between(cohort, post_end)
        & carrier_market["market"].isin(eligibility.index)
    ]
    post_counts = same_carrier_post.groupby("market", observed=True)[
        "quarter"
    ].nunique()
    eligibility["control_post_active_quarters"] = post_counts
    eligibility["control_post_active_quarters"] = (
        eligibility["control_post_active_quarters"].fillna(0).astype(int)
    )
    eligibility = eligibility.loc[
        eligibility["control_post_active_quarters"].eq(absence_quarters)
    ]

    comparison_end = cohort + rules.require_other_service_quarters - 1
    other_post = carrier_market.loc[
        carrier_market["carrier"].ne(carrier)
        & carrier_market["active"]
        & carrier_market["quarter"].between(cohort, comparison_end)
        & carrier_market["market"].isin(eligibility.index)
    ]
    other_counts = other_post.groupby("market", observed=True)["quarter"].nunique()
    eligibility["other_service_quarters"] = other_counts
    eligibility["other_service_quarters"] = (
        eligibility["other_service_quarters"].fillna(0).astype(int)
    )
    eligibility = eligibility.loc[
        eligibility["other_service_quarters"].ge(rules.require_other_service_quarters)
    ]

    if not events.empty and not eligibility.empty:
        first_treatment = _first_market_events(events).set_index("market")["cohort"]
        eligibility["control_treatment_quarter"] = first_treatment
        eligibility = eligibility.loc[
            eligibility["control_treatment_quarter"].isna()
            | eligibility["control_treatment_quarter"].gt(post_end)
        ]
    return eligibility.reset_index()
