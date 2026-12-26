"""Join DB1B fares to T-100 Market traffic by route, carrier and quarter."""

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

from ...ingestion.common.periods import expand
from ...ingestion.t100_mark import read_t100_mark
from ..db1b import load_db1b

_AIRPORTS = ["ALB", "SYR", "DEN", "MCO"]
_HOME_AIRPORTS = ["ALB", "SYR"]
_KEYS = ["year", "quarter", "origin", "dest", "carrier"]
_DB1B_COLUMNS = (
    "year",
    "quarter",
    "origin",
    "dest",
    "reporting_carrier",
    "bulk_fare",
    "passengers",
    "mkt_fare",
    "mkt_coupons",
)
_T100_NAMES = {
    "YEAR": "year",
    "QUARTER": "quarter",
    "ORIGIN": "origin",
    "DEST": "dest",
    "UNIQUE_CARRIER": "carrier",
    "PASSENGERS": "t100_passengers",
    "DISTANCE": "distance",
    "FREIGHT": "freight",
    "MAIL": "mail",
}


def build_joined_rows(
    raw_folder: Path, *, on_tickets: Callable[[pd.DataFrame], object] | None = None
) -> pd.DataFrame:
    """Return one row per quarter, directed route and carrier found in both sources.

    Reads ``raw_folder/db1b`` for 2021Q4 to 2023Q4 and ``raw_folder/t100_mark`` for the years
    covering it. ``log_average_fare`` is the log of fare paid per ticket over non-bulk fares.
    ``distance``, like the other T-100 columns, is summed over every row of the key.
    ``on_tickets`` is called once per quarter with that quarter's non-bulk DB1B rows of every
    route, so that a caller can total them without reading DB1B again.
    """
    fares = pd.concat(
        [
            _fares(raw_folder / "db1b", period, on_tickets)
            for period in expand("quarter", "2021Q4", "2023Q4")
        ],
        ignore_index=True,
    )
    traffic = _traffic(raw_folder / "t100_mark")
    joined = fares.merge(traffic, on=_KEYS, how="inner", validate="one_to_one")
    return joined.sort_values(_KEYS, ignore_index=True)


def _fares(
    folder: Path, period: str, on_tickets: Callable[[pd.DataFrame], object] | None
) -> pd.DataFrame:
    tickets = load_db1b(folder, period, columns=_DB1B_COLUMNS)
    tickets = tickets[tickets["bulk_fare"] == 0]
    if on_tickets is not None:
        on_tickets(tickets)
    tickets = _thesis_routes(tickets)
    tickets = tickets.rename(columns={"reporting_carrier": "carrier"})
    tickets["revenue"] = tickets["mkt_fare"] * tickets["passengers"]
    rows = tickets.groupby(_KEYS, as_index=False).agg(
        route_revenue=("revenue", "sum"),
        db1b_passengers=("passengers", "sum"),
        flight_segments=("mkt_coupons", "mean"),
    )
    average_fare = rows["route_revenue"] / rows["db1b_passengers"]
    rows.insert(len(_KEYS), "log_average_fare", np.log(average_fare.clip(lower=1e-10)))
    return rows


def _traffic(folder: Path) -> pd.DataFrame:
    rows = read_t100_mark(folder, expand("year", "2021", "2023"), list(_T100_NAMES))
    rows = _thesis_routes(rows.rename(columns=_T100_NAMES))
    return rows.groupby(_KEYS, as_index=False)[
        ["t100_passengers", "distance", "freight", "mail"]
    ].sum()


def _thesis_routes(rows: pd.DataFrame) -> pd.DataFrame:
    origin, dest = rows["origin"], rows["dest"]
    within = origin.isin(_AIRPORTS) & dest.isin(_AIRPORTS)
    home = origin.isin(_HOME_AIRPORTS) | dest.isin(_HOME_AIRPORTS)
    return rows[within & home]
