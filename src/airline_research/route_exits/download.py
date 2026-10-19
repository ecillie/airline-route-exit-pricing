"""Marketing-carrier data downloads for monthly route-exit analysis."""

import argparse
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

from ..bts import discover_files
from .config import MARKETING_FORM_PARAMS as MARKETING_FORM_PARAMS
from .config import MARKETING_FORM_URL as MARKETING_FORM_URL
from .domain import MonthlyExitOptions
from .raw_download import download_raw_marketing_month


def download_marketing_month(
    session: requests.Session, directory: Path, year: int, month: int
) -> None:
    destination = directory / f"Marketing_Carrier_On_Time_{year}_{month}.zip"
    from ..gathering.cache import ensure, managed

    if managed(destination):
        ensure(destination)
        print(f"Using Parquet data for {destination}")
        return
    download_raw_marketing_month(session, directory, year, month)


def _inferred_year_range(
    options: MonthlyExitOptions,
) -> tuple[int, int]:
    if options.start_month and options.end_month:
        return (
            int(pd.Period(options.start_month, freq="M").year),
            int(pd.Period(options.end_month, freq="M").year),
        )
    t100_years = [
        int(match.group(1))
        for path in discover_files(list(options.t100), label="T-100 input")
        if (match := re.search(r"(20\d{2})", path.name))
    ]
    if not t100_years:
        raise ValueError(
            "Could not infer years; provide --start-month and --end-month."
        )
    return min(t100_years), max(t100_years)


def ensure_marketing_data(args: argparse.Namespace) -> None:
    ensure_marketing_data_with_options(
        MonthlyExitOptions(
            t100=tuple(args.t100),
            marketing_data=args.marketing_data,
            start_month=args.start_month,
            end_month=args.end_month,
        )
    )


def ensure_marketing_data_with_options(
    options: MonthlyExitOptions,
) -> None:
    start = pd.Period(options.start_month, freq="M") if options.start_month else None
    end = pd.Period(options.end_month, freq="M") if options.end_month else None
    first_year, last_year = _inferred_year_range(options)
    options.marketing_data.mkdir(parents=True, exist_ok=True)
    first_period = start or pd.Period(f"{first_year}-01", freq="M")
    last_period = end or pd.Period(f"{last_year}-12", freq="M")
    periods = list(pd.period_range(first_period, last_period, freq="M"))

    def fetch(period: pd.Period) -> None:
        session = requests.Session()
        session.headers.update(
            {"User-Agent": "EconResearch-CarrierExit/1.0 (BTS public data)"}
        )
        for attempt in range(1, 4):
            try:
                download_marketing_month(
                    session, options.marketing_data, period.year, period.month
                )
                break
            except (requests.RequestException, RuntimeError) as exc:
                if attempt == 3:
                    raise RuntimeError(
                        f"Could not download marketing data for {period}: {exc}"
                    ) from exc
                print(f"Download attempt {attempt} failed; retrying ...")
                time.sleep(2**attempt)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(fetch, periods))
