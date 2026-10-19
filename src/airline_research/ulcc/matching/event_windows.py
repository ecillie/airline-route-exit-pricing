"""Measure observed ULCC presence and absence spells around an exit.

Presence runs backward from the exit quarter while service is active; absence
runs forward while inactive. Boundary flags identify spells censored by the
observed sample rather than claiming service behavior outside the sample.
"""

import pandas as pd

from .eligibility import _first_market_events
from .quarters import as_quarters


def _active_quarters(values: pd.Series) -> frozenset[pd.Period]:
    return frozenset(values)


def scan_event_window_lengths(
    carrier_market: pd.DataFrame, events: pd.DataFrame
) -> pd.DataFrame:
    carrier_market = as_quarters(carrier_market)
    result = _first_market_events(events)
    if result.empty:
        return result.assign(
            pre_presence_quarters=pd.Series(dtype="int64"),
            absence_quarters=pd.Series(dtype="int64"),
        )
    sample_start = carrier_market["quarter"].min()
    sample_end = carrier_market["quarter"].max()
    active = (
        carrier_market.loc[carrier_market["active"]]
        .groupby(["market", "carrier"], observed=True)["quarter"]
        .agg(_active_quarters)
    )

    rows: list[dict] = []
    for event in result.to_dict("records"):
        cohort = event["cohort"]
        active_quarters = active.get(
            (event["market"], event["exiting_carrier"]), frozenset()
        )
        pre_length = 0
        quarter = cohort - 1
        while quarter >= sample_start and quarter in active_quarters:
            pre_length += 1
            quarter -= 1
        absence_length = 0
        quarter = cohort
        while quarter <= sample_end and quarter not in active_quarters:
            absence_length += 1
            quarter += 1
        event.update(
            {
                "pre_presence_quarters": pre_length,
                "absence_quarters": absence_length,
                "pre_window_start": str(cohort - pre_length),
                "absence_window_end": str(cohort + absence_length - 1),
                "pre_presence_left_censored": bool(
                    pre_length > 0 and cohort - pre_length == sample_start
                ),
                "absence_right_censored": bool(
                    absence_length > 0 and cohort + absence_length - 1 == sample_end
                ),
            }
        )
        rows.append(event)
    return pd.DataFrame(rows)
