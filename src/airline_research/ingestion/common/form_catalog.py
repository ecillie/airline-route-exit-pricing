"""Immutable BTS Form archive recipes independent of cache admission."""

from dataclasses import dataclass


@dataclass(slots=True, frozen=True)
class FormSpec:
    key: str
    form_code: str
    table_parameter: str
    subdirectory: str
    filename: str
    fields: tuple[str, ...]
    required_aliases: tuple[tuple[str, ...], ...]
    monthly: bool = False


def form_specs() -> tuple[FormSpec, ...]:
    return (
        FormSpec(
            key="p12",
            form_code="FMI",
            table_parameter="Nv4 Pn44vr4 Sv0n0pvny",
            subdirectory="business_model/p12",
            filename="Schedule_P12_{year}.zip",
            fields=(
                "YEAR",
                "QUARTER",
                "UNIQUE_CARRIER",
                "UNIQUE_CARRIER_NAME",
                "REGION",
                "UNIQUE_CARRIER_ENTITY",
                "OP_EXPENSES",
                "TRANS_REV_PAX",
                "OP_REVENUES",
                "PROP_BAG",
                "RES_CANCEL_FEES",
            ),
            required_aliases=(
                ("YEAR",),
                ("UNIQUE_CARRIER", "UNIQUECARRIER"),
                ("OP_EXPENSES", "OPEXPENSES"),
                ("TRANS_REV_PAX", "TRANSREVPAX"),
                ("OP_REVENUES", "OPREVENUES"),
            ),
        ),
        FormSpec(
            key="p6",
            form_code="FME",
            table_parameter="Nv4 Pn44vr4 Sv0n0pvny",
            subdirectory="business_model/p6",
            filename="Schedule_P6_{year}.zip",
            fields=(
                "YEAR",
                "QUARTER",
                "UNIQUE_CARRIER",
                "UNIQUE_CARRIER_NAME",
                "REGION",
                "UNIQUE_CARRIER_ENTITY",
                "SALARIES_BENEFITS",
            ),
            required_aliases=(
                ("YEAR",),
                ("UNIQUE_CARRIER", "UNIQUECARRIER"),
                ("SALARIES_BENEFITS", "SALARIESBENEFITS"),
            ),
        ),
        FormSpec(
            key="p10",
            form_code="GDF",
            table_parameter="Nv4 Pn44vr4 Sv0n0pvny",
            subdirectory="business_model/p10",
            filename="Schedule_P10_{year}.zip",
            fields=(
                "YEAR",
                "UNIQUE_CARRIER",
                "UNIQUE_CARRIER_NAME",
                "ENTITY",
                "PILOTS_COPILOTS",
                "OTHER_FLT_PERS",
                "TOTAL",
            ),
            required_aliases=(
                ("YEAR",),
                ("UNIQUE_CARRIER", "UNIQUECARRIER"),
                ("PILOTS_COPILOTS", "PILOTSCOPILOTS"),
                ("OTHER_FLIGHT_PERSONNEL", "OTHERFLIGHTPERSONNEL", "OTHER_FLT_PERS"),
                ("TOTAL",),
            ),
        ),
        FormSpec(
            key="b43",
            form_code="GEH",
            table_parameter="Nv4 Pn44vr4 Sv0n0pvny",
            subdirectory="business_model/b43",
            filename="Schedule_B43_{year}.zip",
            fields=(
                "YEAR",
                "UNIQUE_CARRIER",
                "UNIQUE_CARRIER_NAME",
                "TAIL_NUMBER",
                "AIRCRAFT_STATUS",
                "OPERATING_STATUS",
                "MANUFACTURER",
                "AIRCRAFT_TYPE",
                "MODEL",
            ),
            required_aliases=(
                ("YEAR",),
                ("UNIQUE_CARRIER", "UNIQUECARRIER"),
                ("TAIL_NUMBER", "TAILNUMBER"),
                ("MODEL", "AIRCRAFT_TYPE", "AIRCRAFTTYPE"),
            ),
        ),
    )
