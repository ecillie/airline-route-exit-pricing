"""Fetch one FRED series as CSV from ALFRED and check that it is the series that was asked for."""

import io
import re
from collections.abc import Sequence
from datetime import date

import pandas as pd
import requests

CSV_URL = "https://alfred.stlouisfed.org/graph/alfredgraph.csv"


def series_url(series_id: str, as_of: str | None = None) -> str:
    """Return the CSV address of ``series_id``, as published on ``as_of`` (YYYY-MM-DD) if given."""
    url = f"{CSV_URL}?id={series_id}"
    if as_of is None:
        return url
    return f"{url}&vintage_date={date.fromisoformat(as_of).isoformat()}"


def fetch_series(
    session: requests.Session,
    series_id: str,
    dates: Sequence[str],
    *,
    as_of: str | None = None,
) -> pd.DataFrame:
    """Return ``observation_date`` and ``value`` for exactly the given observation ``dates``.

    The address is undocumented and answers a date it cannot serve with today's values, so the
    response is rejected with ValueError unless its header names ``series_id`` and, when
    ``as_of`` is given, that date, and it has one number for every wanted date.
    """
    response = session.get(series_url(series_id, as_of), timeout=(30, 180))
    response.raise_for_status()

    stamp = r"\d{8}" if as_of is None else date.fromisoformat(as_of).strftime("%Y%m%d")
    header = response.text.partition("\n")[0].strip()
    if re.fullmatch(f"observation_date,{re.escape(series_id)}_{stamp}", header) is None:
        raise ValueError(
            f"FRED did not return series {series_id} as of {as_of or 'today'}; "
            f"first line was {header[:80]!r}"
        )

    frame = pd.read_csv(io.StringIO(response.text), dtype=str)
    frame.columns = ["observation_date", "value"]
    frame["observation_date"] = pd.to_datetime(frame["observation_date"], format="%Y-%m-%d")
    wanted = pd.to_datetime(list(dates), format="%Y-%m-%d")
    frame = frame[frame["observation_date"].isin(wanted)].copy()
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.dropna().sort_values("observation_date", ignore_index=True)
    if frame["observation_date"].to_list() != sorted(wanted):
        raise ValueError(
            f"FRED series {series_id} does not have exactly one value for each of "
            f"{dates[0]} to {dates[-1]}"
        )
    return frame
