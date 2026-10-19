"""Construct monthly route-exit event and summary tables."""

from collections.abc import Iterable
from typing import Protocol, cast, runtime_checkable

import pandas as pd


@runtime_checkable
class SummaryEventRow(Protocol):
    route: str
    carrier: str
    airline: object
    departures_in_prior_12: float
    airport_1: str
    airport_2: str


def build_summary_tables(
    events: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    airline_columns = [
        "Carrier Code",
        "Airline",
        "Affected Routes",
        "Exit Events",
        "Performed Flights",
        "Routes",
    ]
    airport_columns = [
        "Airport",
        "Affected Routes",
        "Affected Airlines",
        "Exit Events",
        "Performed Flights",
        "Airlines",
        "Routes",
    ]
    if events.empty:
        return pd.DataFrame(columns=pd.Index(airline_columns)), pd.DataFrame(
            columns=pd.Index(airport_columns)
        )

    airline_rows = [
        {
            "Carrier Code": carrier,
            "Airline": airline if pd.notna(airline) else "Name unavailable",
            "Affected Routes": int(group["route"].nunique()),
            "Exit Events": int(len(group)),
            "Performed Flights": float(group["departures_in_prior_12"].sum()),
            "Routes": ", ".join(sorted(group["route"].unique())),
        }
        for (carrier, airline), group in cast(
            Iterable[tuple[tuple[str, object], pd.DataFrame]],
            events.groupby(["carrier", "airline"], dropna=False, observed=True),
        )
    ]
    airline_table = pd.DataFrame(
        airline_rows, columns=pd.Index(airline_columns)
    ).sort_values(["Performed Flights", "Carrier Code"], ascending=[False, True])

    airport_records = [
        {
            "Airport": airport,
            "Route": event.route,
            "Carrier Code": event.carrier,
            "Airline": (
                event.airline if pd.notna(event.airline) else "Name unavailable"
            ),
            "Performed Flights": float(event.departures_in_prior_12),
        }
        for event in cast(Iterable[SummaryEventRow], events.itertuples(index=False))
        for airport in (event.airport_1, event.airport_2)
    ]
    airport_events = pd.DataFrame(airport_records)
    airport_rows = []
    for airport, group in airport_events.groupby("Airport", observed=True):
        airline_labels = sorted(
            {
                f"{row[0]} - {row[1]}"
                for row in group[["Carrier Code", "Airline"]].itertuples(
                    index=False, name=None
                )
            }
        )
        airport_rows.append(
            {
                "Airport": airport,
                "Affected Routes": int(group["Route"].nunique()),
                "Affected Airlines": int(group["Carrier Code"].nunique()),
                "Exit Events": int(len(group)),
                "Performed Flights": float(group["Performed Flights"].sum()),
                "Airlines": ", ".join(airline_labels),
                "Routes": ", ".join(sorted(group["Route"].unique())),
            }
        )
    airport_table = pd.DataFrame(
        airport_rows, columns=pd.Index(airport_columns)
    ).sort_values(["Performed Flights", "Airport"], ascending=[False, True])
    return airline_table.reset_index(drop=True), airport_table.reset_index(drop=True)


def build_event_table(events: pd.DataFrame) -> pd.DataFrame:
    columns = [
        "Nonstop Route",
        "Airport 1",
        "Airport 2",
        "Exiting Carrier",
        "Exiting Airline",
        "Last Service Month",
        "Exit Start Month",
        "Another Airline on Route at Exit",
        "Other Airlines Flying Same Route at Exit",
        "Other Airline Count",
        "Other Airline Performed Flights in Exit Month",
        "Continuous Other-Airline Service Months After Exit",
        "Continuous Other-Airline Service Through",
        "Other-Airline Continuation Status",
        "Airlines During Continuous Service",
        "Exiting Airline Performed Flights in Prior 12 Months",
        "Operating Carriers in Prior 12 Months",
        "One-Year Absence Verified Through",
        "Return Month",
        "Observed Absence Months",
        "Exit Status",
    ]
    if events.empty:
        return pd.DataFrame(columns=pd.Index(columns))
    table = pd.DataFrame(
        {
            "Nonstop Route": events["route"],
            "Airport 1": events["airport_1"],
            "Airport 2": events["airport_2"],
            "Exiting Carrier": events["carrier"],
            "Exiting Airline": events["airline"].fillna("Name unavailable"),
            "Last Service Month": events["last_service_month"],
            "Exit Start Month": events["exit_start_month"],
            "Another Airline on Route at Exit": events[
                "competing_airline_count_at_exit"
            ]
            .gt(0)
            .map({True: "Yes", False: "No"}),
            "Other Airlines Flying Same Route at Exit": events[
                "competing_airlines_at_exit"
            ],
            "Other Airline Count": events["competing_airline_count_at_exit"],
            "Other Airline Performed Flights in Exit Month": events[
                "competing_departures_at_exit"
            ],
            "Continuous Other-Airline Service Months After Exit": events[
                "continuous_other_airline_service_months"
            ],
            "Continuous Other-Airline Service Through": events[
                "continuous_other_airline_service_through"
            ],
            "Other-Airline Continuation Status": events[
                "other_airline_continuation_status"
            ],
            "Airlines During Continuous Service": events[
                "airlines_during_continuous_service"
            ],
            "Exiting Airline Performed Flights in Prior 12 Months": events[
                "departures_in_prior_12"
            ],
            "Operating Carriers in Prior 12 Months": events[
                "operating_carriers_prior_12"
            ],
            "One-Year Absence Verified Through": events[
                "one_year_absence_verified_through"
            ],
            "Return Month": events["return_month"],
            "Observed Absence Months": events["observed_absence_months"],
            "Exit Status": events["exit_status"],
        },
        columns=pd.Index(columns),
    )
    return table.sort_values(
        ["Exit Start Month", "Exiting Carrier", "Nonstop Route"]
    ).reset_index(drop=True)
