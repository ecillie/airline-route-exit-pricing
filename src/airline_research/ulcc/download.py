"""Download official BTS inputs used by the quarterly ULCC pipeline."""

import argparse
import time
from collections.abc import Sequence
from pathlib import Path
from typing import cast

import pandas as pd
import requests

from ..bts import stream_response_to_zip, valid_zip
from .domain import QuarterlyExitOptions
from .raw_download import T100_FORM_URL as T100_FORM_URL
from .raw_download import download_raw_t100_year

DB1B_LAST_QUARTER = cast(pd.Period, pd.Period("2025Q2", freq="Q"))
DB1B_URL = (
    "https://transtats.bts.gov/PREZIP/"
    "Origin_and_Destination_Survey_DB1BMarket_{year}_{quarter}.zip"
)


def requested_period(args: argparse.Namespace) -> tuple[pd.Period, pd.Period]:
    return requested_period_from_bounds(args.start_quarter, args.end_quarter)


def requested_period_for_options(
    options: QuarterlyExitOptions,
) -> tuple[pd.Period, pd.Period]:
    return requested_period_from_bounds(options.start_quarter, options.end_quarter)


def requested_period_from_bounds(
    start_quarter: str | None, end_quarter: str | None
) -> tuple[pd.Period, pd.Period]:
    if not start_quarter or not end_quarter:
        raise ValueError("--download requires both --start-quarter and --end-quarter.")
    start = cast(pd.Period, pd.Period(start_quarter, freq="Q"))
    end = cast(pd.Period, pd.Period(end_quarter, freq="Q"))
    if end.ordinal < start.ordinal:
        raise ValueError("--end-quarter must not precede --start-quarter.")
    return start, end


def first_directory(inputs: Sequence[str], label: str) -> Path:
    if len(inputs) != 1:
        raise ValueError(
            f"--download expects one {label} directory, not multiple paths."
        )
    path = Path(inputs[0]).expanduser()
    if path.exists() and not path.is_dir():
        raise ValueError(f"Download destination is not a directory: {path}")
    path.mkdir(parents=True, exist_ok=True)
    return path


def download_db1b(
    session: requests.Session,
    directory: Path,
    start: pd.Period,
    end: pd.Period,
) -> None:
    available_end = (
        end if end.ordinal <= DB1B_LAST_QUARTER.ordinal else DB1B_LAST_QUARTER
    )
    if start.ordinal > available_end.ordinal:
        raise ValueError(
            "Quarterly DB1B is only available through 2025Q2. "
            "Use a start quarter no later than 2025Q2."
        )
    if end.ordinal > DB1B_LAST_QUARTER.ordinal:
        print(
            "Note: DB1B ended after 2025Q2; fare outcomes will stop there. "
            "Later T-100 operating quarters can still be included."
        )
    for quarter in pd.period_range(start, available_end, freq="Q"):
        destination = directory / f"DB1BMarket_{quarter}.zip"
        from ..gathering.cache import ensure, managed

        if managed(destination):
            ensure(destination)
            print(f"Using Parquet data for {destination}")
            continue
        if valid_zip(destination):
            print(f"Using existing {destination}")
            continue
        url = DB1B_URL.format(year=quarter.year, quarter=quarter.quarter)
        print(f"Downloading DB1B {quarter} ...", flush=True)
        response = session.get(url, stream=True, timeout=(30, 900))
        stream_response_to_zip(response, destination)


def download_t100_year(session: requests.Session, directory: Path, year: int) -> None:
    destination = directory / f"T100_Domestic_Segment_{year}.zip"
    from ..gathering.cache import ensure, managed

    if managed(destination):
        ensure(destination)
        print(f"Using Parquet data for {destination}")
        return
    download_raw_t100_year(session, directory, year)


def download_inputs(args: argparse.Namespace) -> None:
    download_inputs_with_options(
        QuarterlyExitOptions(
            t100=tuple(args.t100),
            db1b=tuple(args.db1b),
            start_quarter=args.start_quarter,
            end_quarter=args.end_quarter,
        )
    )


def download_inputs_with_options(
    options: QuarterlyExitOptions,
) -> None:
    start, end = requested_period_for_options(options)
    t100_directory = first_directory(options.t100, "T-100")
    db1b_directory = first_directory(options.db1b, "DB1B")
    session = requests.Session()
    session.headers.update(
        {"User-Agent": "EconResearch-ULCCExit/1.0 (BTS public-data download)"}
    )
    for year in range(start.year, end.year + 1):
        for attempt in range(1, 4):
            try:
                download_t100_year(session, t100_directory, year)
                break
            except (requests.RequestException, RuntimeError) as exc:
                if attempt == 3:
                    raise RuntimeError(
                        f"Could not download T-100 {year} after 3 attempts: {exc}"
                    ) from exc
                print(f"T-100 {year} attempt {attempt} failed; retrying ...")
                time.sleep(2**attempt)
    download_db1b(session, db1b_directory, start, end)
