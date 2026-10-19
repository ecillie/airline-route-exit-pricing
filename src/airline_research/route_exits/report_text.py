"""Construct monthly route-exit text reports."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol, cast, runtime_checkable

import pandas as pd


@dataclass(slots=True, kw_only=True, frozen=True)
class TextReportOptions:
    directional: bool
    carrier_level: str
    all_service_classes: bool
    service_classes: tuple[str, ...]
    min_active_departures: float
    min_absence_months: int
    min_active_months_before_exit: int
    min_performed_flights_before_exit: float
    require_competing_airline_at_exit: bool


@runtime_checkable
class TextEventRow(Protocol):
    airport_1: str
    airport_2: str
    city_1: object
    city_2: object
    airline: object
    active_months_in_prior_12: int
    departures_in_prior_12: float
    seats_in_prior_12: float
    passengers_in_prior_12: float
    carrier: str
    operating_carriers_prior_12: str
    first_observed_service_month: str
    last_service_month: str
    exit_start_month: str
    competing_airlines_at_exit: str
    continuous_other_airline_service_months: int
    continuous_other_airline_service_through: str | None
    other_airline_continuation_status: str
    airlines_during_continuous_service: str
    one_year_absence_verified_through: str
    return_month: str | None
    absence_observed_through: str
    observed_absence_months: int
    exit_status: str


def format_number(value) -> str:
    if pd.isna(value):
        return ""
    return f"{float(value):,.0f}"


def build_text_report(
    events: pd.DataFrame,
    *,
    options: TextReportOptions,
    rows_read: int,
) -> str:
    route_definition = (
        "directional airport pair" if options.directional else "undirected airport pair"
    )
    if options.carrier_level == "marketing":
        service_definition = (
            "BTS Marketing Carrier On-Time scheduled domestic flights; "
            "cancelled flights do not establish active service"
        )
    else:
        service_definition = (
            "all T-100 service classes"
            if options.all_service_classes
            else "T-100 service class(es) " + ", ".join(options.service_classes)
        )
    lines = [
        "AIRLINE NONSTOP ROUTE EXIT EVENTS",
        "",
        f"Carrier level: {options.carrier_level}",
        f"Route definition: {route_definition}",
        "Connecting options: ignored; only nonstop flight records are examined",
        f"Service included: {service_definition}",
        (
            "Active route-month: at least "
            f"{options.min_active_departures:g} performed departure(s)"
            + ("" if options.carrier_level == "marketing" else " and positive seats")
        ),
        f"Exit requirement: at least {options.min_absence_months} consecutive inactive months",
        f"Minimum active months in prior 12: {options.min_active_months_before_exit}",
        (
            "Minimum performed flights in prior 12: "
            f"{options.min_performed_flights_before_exit:g}"
        ),
        (
            "Competition at exit: "
            + (
                "required; at least one other airline must have a performed "
                "nonstop flight on the exact airport pair in the exit-start month"
                if options.require_competing_airline_at_exit
                else (
                    "recorded as a statistic only and not required for an event "
                    "to qualify"
                )
            )
        ),
        (
            "Route-continuation measure: consecutive months beginning in the "
            "exit-start month with at least one different airline performing a "
            "nonstop flight on the exact airport pair; ends at the first month "
            "with no other airline"
        ),
        f"Raw source rows read: {rows_read:,}",
        f"Qualifying exit episodes: {len(events):,}",
        "",
    ]
    rows = cast(Iterable[TextEventRow], events.itertuples(index=False))
    for index, event in enumerate(rows, start=1):
        location = f"{event.airport_1}-{event.airport_2}"
        if pd.notna(event.city_1) or pd.notna(event.city_2):
            location += f" ({event.city_1} / {event.city_2})"
        airline = event.airline if pd.notna(event.airline) else "Name unavailable"
        carrier_label = (
            "Marketing carrier" if options.carrier_level == "marketing" else "Carrier"
        )
        prior_service_line = (
            (
                "   Prior 12 months: "
                f"{event.active_months_in_prior_12} active month(s), "
                f"{format_number(event.departures_in_prior_12)} performed flights"
            )
            if options.carrier_level == "marketing"
            else (
                "   Prior 12 months: "
                f"{event.active_months_in_prior_12} active month(s), "
                f"{format_number(event.departures_in_prior_12)} departures, "
                f"{format_number(event.seats_in_prior_12)} seats, "
                f"{format_number(event.passengers_in_prior_12)} passengers"
            )
        )
        lines.extend(
            [
                f"{index}. {carrier_label}: {event.carrier} - {airline}",
                (
                    "   Operating carrier(s) in prior 12 months: "
                    f"{event.operating_carriers_prior_12}"
                ),
                f"   Nonstop route: {location}",
                f"   First observed service: {event.first_observed_service_month}",
                f"   Last service before exit: {event.last_service_month}",
                f"   Exit began: {event.exit_start_month}",
                (
                    "   Other airline(s) flying the same nonstop route in the "
                    f"exit month: {event.competing_airlines_at_exit}"
                ),
                (
                    "   Continuous service by other airlines after exit: "
                    f"{event.continuous_other_airline_service_months} month(s)"
                    + (
                        " through " + event.continuous_other_airline_service_through
                        if event.continuous_other_airline_service_through
                        else ""
                    )
                    + f"; {event.other_airline_continuation_status}"
                ),
                (
                    "   Airline(s) during that continuous service: "
                    f"{event.airlines_during_continuous_service}"
                ),
                (
                    "   One-year absence verified through: "
                    f"{event.one_year_absence_verified_through}"
                ),
                (
                    f"   Return: {event.return_month}"
                    if event.return_month
                    else (
                        "   Return: none observed through "
                        f"{event.absence_observed_through}"
                    )
                ),
                (
                    f"   Observed absence: {event.observed_absence_months} month(s); "
                    f"{event.exit_status}"
                ),
                prior_service_line,
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"
