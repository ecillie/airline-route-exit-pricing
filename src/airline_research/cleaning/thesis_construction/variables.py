"""The thesis table's variables, its quarterly macro series and the passenger totals."""

import numpy as np
import pandas as pd

_LOW_COST_CARRIERS = ["WN", "NK", "F9", "G4", "SY"]
_TREATED_AIRPORT = "ALB"
_FIRST_POST_QUARTER = (2022, 4)
_COLUMNS = [
    "year",
    "quarter",
    "origin",
    "dest",
    "carrier",
    "log_average_fare",
    "treatment",
    "post",
    "treatment_post",
    "log_passengers",
    "supply_passengers",
    "distance",
    "gdp_growth",
    "jet_fuel_price",
    "route_revenue",
    "db1b_passengers",
    "flight_segments",
    "low_cost_carrier",
    "freight",
    "mail",
]


def quarterly_macro(gdp: pd.DataFrame, jet_fuel: pd.DataFrame) -> pd.DataFrame:
    """Return ``year``, ``quarter``, ``gdp_growth`` and ``jet_fuel_price`` for 2021Q4 to 2023Q4.

    ``gdp`` holds quarterly levels and ``jet_fuel`` monthly prices, each by
    ``observation_date``. Growth is the fraction of change on the quarter before, so GDP is
    needed from 2021Q3; the price is the mean of the quarter's three months. A missing
    quarter or month raises ``ValueError``.
    """
    levels = _complete(gdp, "gdp", pd.period_range("2021Q3", "2023Q4", freq="Q"))
    months = pd.period_range("2021-10", "2023-12", freq="M")
    prices = _complete(jet_fuel, "jet_fuel_price", months)
    macro = pd.DataFrame(
        {
            "gdp_growth": levels.pct_change().iloc[1:],
            "jet_fuel_price": prices.groupby(months.asfreq("Q")).mean(),
        }
    )
    macro = macro.assign(
        year=[period.year for period in macro.index],
        quarter=[period.quarter for period in macro.index],
    )
    return macro.reset_index(drop=True)


def add_variables(joined: pd.DataFrame, macro: pd.DataFrame) -> pd.DataFrame:
    """Return the thesis table: the joined rows with the model variables and ``macro``."""
    rows = joined.merge(macro, on=["year", "quarter"], how="left", validate="many_to_one")
    first_year, first_quarter = _FIRST_POST_QUARTER
    treated = (rows["origin"] == _TREATED_AIRPORT) | (rows["dest"] == _TREATED_AIRPORT)
    post = (rows["year"] > first_year) | (
        (rows["year"] == first_year) & (rows["quarter"] >= first_quarter)
    )
    rows = rows.rename(columns={"t100_passengers": "supply_passengers"})
    rows["treatment"] = treated.astype("int64")
    rows["post"] = post.astype("int64")
    rows["treatment_post"] = rows["treatment"] * rows["post"]
    rows["log_passengers"] = np.log1p(rows["supply_passengers"])
    rows["low_cost_carrier"] = rows["carrier"].isin(_LOW_COST_CARRIERS).astype("int64")
    return rows[_COLUMNS]


def passenger_totals(tickets: pd.DataFrame) -> pd.DataFrame:
    """Return ``year``, ``quarter``, ``group`` and ``passengers`` for ALB, SYR and National.

    An airport counts the tickets with it as origin or destination; National counts all.
    """
    passengers = tickets["passengers"]
    origin, dest = tickets["origin"], tickets["dest"]
    groups = {
        airport: passengers.where((origin == airport) | (dest == airport), 0.0)
        for airport in ("ALB", "SYR")
    }
    groups["National"] = passengers
    totals = tickets[["year", "quarter"]].assign(**groups)
    totals = totals.groupby(["year", "quarter"], as_index=False).sum()
    return totals.melt(["year", "quarter"], var_name="group", value_name="passengers")


def _complete(series: pd.DataFrame, column: str, periods: pd.PeriodIndex) -> pd.Series:
    """Return ``column`` for exactly ``periods``, refusing any that is absent or blank."""
    dates = pd.PeriodIndex(series["observation_date"], freq=periods.freq)
    values = series.set_index(dates)[column].reindex(periods)
    missing = [str(period) for period in values.index[values.isna()]]
    if missing:
        raise ValueError(f"No {column} value for {missing}")
    return values
