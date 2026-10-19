"""Identify sustained terminal ULCC exits from carrier-quarter operations."""

from collections.abc import Iterable
from typing import cast

import numpy as np
import pandas as pd

from .config import ExitRules
from .policy import ExitEligibilityPolicy


def complete_ulcc_grid(
    carrier_market: pd.DataFrame, ulcc_codes: set[str]
) -> pd.DataFrame:
    observed = carrier_market[carrier_market["carrier"].isin(ulcc_codes)].copy()
    if observed.empty:
        raise ValueError(
            "No ULCC observations found. Check --ulcc codes and carrier columns."
        )
    global_quarters = pd.period_range(
        carrier_market["quarter"].min(), carrier_market["quarter"].max(), freq="Q"
    )
    identities = observed[
        ["market", "airport_1", "airport_2", "carrier"]
    ].drop_duplicates()
    grid = identities.merge(
        pd.DataFrame({"quarter": global_quarters}), how="cross"
    ).merge(
        observed,
        on=["market", "airport_1", "airport_2", "carrier", "quarter"],
        how="left",
    )
    for column in (
        "departures",
        "seats",
        "passengers",
        "arr_delay_total",
        "cancellations",
    ):
        grid[column] = grid[column].fillna(0)
    grid["active"] = grid["active"].astype("boolean").fillna(False).astype(bool)
    return grid.sort_values(["market", "carrier", "quarter"])


def active_carrier_index(
    carrier_market: pd.DataFrame,
) -> dict[tuple[str, pd.Period], frozenset[str]]:
    active = carrier_market.loc[
        carrier_market["active"], ["market", "quarter", "carrier"]
    ]
    return {
        key: frozenset(group["carrier"].dropna().astype(str))
        for key, group in active.groupby(
            ["market", "quarter"], observed=True, sort=False
        )
    }


def identify_exits(
    carrier_market: pd.DataFrame, ulcc_codes: set[str], rules: ExitRules
) -> pd.DataFrame:
    policy = ExitEligibilityPolicy(rules=rules)
    grid = complete_ulcc_grid(carrier_market, ulcc_codes)
    active_carriers = active_carrier_index(carrier_market)
    events: list[dict] = []
    groups = cast(
        Iterable[tuple[tuple[str, str], pd.DataFrame]],
        grid.groupby(["market", "carrier"], observed=True, sort=False),
    )
    for (market, carrier), group in groups:
        group = group.sort_values("quarter").reset_index(drop=True)
        active_indices = np.flatnonzero(group["active"].to_numpy())
        if len(active_indices) == 0:
            continue
        exit_index = int(active_indices[-1]) + 1
        if policy.find_window_violation(len(group), exit_index) is not None:
            continue

        pre = group.iloc[exit_index - rules.min_pre_quarters : exit_index]
        if policy.find_pre_window_violation(len(pre)) is not None:
            continue
        active_pre = int(pre["active"].sum())
        if policy.find_pre_activity_violation(len(pre), active_pre) is not None:
            continue
        pre_departures = float(pre["departures"].sum())
        if policy.find_departures_violation(pre_departures) is not None:
            continue

        post = group.iloc[exit_index : exit_index + rules.min_post_quarters]
        if policy.find_post_service_violation(bool(post["active"].any())) is not None:
            continue

        exit_quarter = group.loc[exit_index, "quarter"]
        remaining_carriers: set[str] = set()
        other_active_quarters = 0
        for quarter_offset in range(rules.require_other_service_quarters):
            quarter_carriers = set(
                active_carriers.get((market, exit_quarter + quarter_offset), ())
            )
            quarter_carriers.discard(str(carrier))
            if len(quarter_carriers) > 0:
                other_active_quarters += 1
                remaining_carriers.update(quarter_carriers)
        if policy.find_other_service_violation(other_active_quarters) is not None:
            continue

        last_pre = pre.iloc[-1]
        first_identity = group.iloc[0]
        events.append(
            {
                "event_id": f"{market}_{carrier}_{exit_quarter}",
                "market": market,
                "airport_1": first_identity["airport_1"],
                "airport_2": first_identity["airport_2"],
                "exiting_carrier": carrier,
                "last_active_quarter": str(last_pre["quarter"]),
                "first_treated_quarter": str(exit_quarter),
                "pre_active_quarters": active_pre,
                "pre_departures": pre_departures,
                "pre_seats": float(pre["seats"].sum()),
                "pre_passengers": float(pre["passengers"].sum()),
                "last_active_departures": float(last_pre["departures"]),
                "last_active_seats": float(last_pre["seats"]),
                "post_zero_quarters_verified": rules.min_post_quarters,
                "other_service_quarters_verified": other_active_quarters,
                "remaining_carriers": "|".join(sorted(remaining_carriers)),
                "n_remaining_carriers": len(remaining_carriers),
            }
        )

    columns = (
        "event_id",
        "market",
        "airport_1",
        "airport_2",
        "exiting_carrier",
        "last_active_quarter",
        "first_treated_quarter",
        "pre_active_quarters",
        "pre_departures",
        "pre_seats",
        "pre_passengers",
        "last_active_departures",
        "last_active_seats",
        "post_zero_quarters_verified",
        "other_service_quarters_verified",
        "remaining_carriers",
        "n_remaining_carriers",
    )
    return pd.DataFrame(events, columns=pd.Index(columns))
