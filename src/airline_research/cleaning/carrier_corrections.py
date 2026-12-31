"""Corrections of carrier details that are wrong in the raw data."""

import pyarrow as pa
import pyarrow.compute as pc

# BTS published Air Choice One's rows of July to December 2022 without its carrier details,
# so these are the ones on its rows of January to June.
_AIR_CHOICE_ONE = {
    "UNIQUE_CARRIER": "3E",
    "UNIQUE_CARRIER_NAME": "Multi-Aero, Inc. d/b/a Air Choice One",
    "CARRIER_NAME": "Multi-Aero, Inc. d/b/a Air Choice One",
    "UNIQUE_CARRIER_ENTITY": "01145",
    "AIRLINE_ID": 21253,
    "CARRIER_GROUP": 1,
    "CARRIER_GROUP_NEW": 6,
}


def correct_carriers(source: str, period: str, table: pa.Table) -> pa.Table:
    """Return the raw table of one period with its known carrier faults corrected.

    Only the 2022 tables of t100 and t100_mark have one; any other table is returned as it is.
    """
    if source not in ("t100", "t100_mark") or period != "2022":
        return table
    # call_function, because ty does not see the kernels pyarrow.compute creates at import.
    code = pc.call_function("utf8_trim_whitespace", [table["UNIQUE_CARRIER"]])
    blank = pc.call_function(
        "or_kleene",
        [
            pc.call_function("is_null", [table["UNIQUE_CARRIER"]]),
            pc.call_function("equal", [code, ""]),
        ],
    )
    faulty = pc.call_function(
        "and_kleene", [pc.call_function("equal", [table["CARRIER"], "3E"]), blank]
    )
    # A missing BTS carrier gives a null, which would blank the row's columns below.
    faulty = pc.call_function("coalesce", [faulty, False])
    for name, value in _AIR_CHOICE_ONE.items():
        position = table.column_names.index(name)
        field = table.schema.field(position)
        column = pc.call_function(
            "if_else", [faulty, pa.scalar(value, type=field.type), table[name]]
        )
        table = table.set_column(position, field, column)
    return table
