"""Combine quarterly ULCC operations, fares, and treatment timing."""

import numpy as np
import pandas as pd


def aggregate_market_operations(carrier_market: pd.DataFrame) -> pd.DataFrame:
    shares = carrier_market.copy()
    totals = shares.groupby(["market", "quarter"], observed=True)[
        "passengers"
    ].transform("sum")
    shares["passenger_share"] = np.divide(
        shares["passengers"],
        totals,
        out=np.zeros(len(shares), dtype=float),
        where=totals.to_numpy() > 0,
    )
    shares["share_squared"] = shares["passenger_share"].pow(2)
    shares["is_active_carrier"] = shares["active"].astype(int)
    return shares.groupby(
        ["market", "airport_1", "airport_2", "quarter"],
        observed=True,
        as_index=False,
    ).agg(
        departures=("departures", "sum"),
        seats=("seats", "sum"),
        t100_passengers=("passengers", "sum"),
        route_distance=("distance", "mean"),
        arr_delay_total=("arr_delay_total", "sum"),
        cancellations=("cancellations", "sum"),
        active_carriers=("is_active_carrier", "sum"),
        passenger_hhi=("share_squared", "sum"),
    )


def build_analysis_panel(
    operations: pd.DataFrame, fares: pd.DataFrame, events: pd.DataFrame
) -> pd.DataFrame:
    panel = operations.merge(
        fares,
        on=["market", "airport_1", "airport_2", "quarter"],
        how="outer",
        validate="one_to_one",
    )
    first_events = pd.DataFrame(
        columns=pd.Index(
            ("market", "first_treated_quarter", "exiting_carrier", "event_id")
        )
    )
    if not events.empty:
        sortable = events.assign(
            _t=pd.PeriodIndex(events["first_treated_quarter"], freq="Q")
        ).sort_values(["market", "_t"])
        first_events = sortable.groupby("market", as_index=False).first()[
            ["market", "first_treated_quarter", "exiting_carrier", "event_id"]
        ]
    panel = panel.merge(first_events, on="market", how="left")
    treatment_period = pd.PeriodIndex(
        panel["first_treated_quarter"].fillna("2100Q1"), freq="Q"
    )
    panel["ever_treated"] = panel["first_treated_quarter"].notna().astype(int)
    panel["post"] = (
        (panel["ever_treated"] == 1) & (panel["quarter"] >= treatment_period)
    ).astype(int)
    panel["relative_quarter"] = panel["quarter"].astype(
        "int64"
    ) - treatment_period.astype("int64")
    panel.loc[panel["ever_treated"] == 0, "relative_quarter"] = pd.NA
    panel["treatment_cohort"] = panel["first_treated_quarter"]
    panel["market_id"] = panel["market"]
    panel["year"] = panel["quarter"].dt.year
    panel["quarter_number"] = panel["quarter"].dt.quarter
    return panel.sort_values(["market", "quarter"])
