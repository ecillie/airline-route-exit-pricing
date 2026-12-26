"""Download official BTS inputs used by the quarterly ULCC pipeline."""

import argparse
import logging
import time
from collections.abc import Sequence
from pathlib import Path
from typing import cast

import pandas as pd
import requests

from ..ingestion import db1b as db1b_ingestion
from ..ingestion import t100 as t100_ingestion
from ..util.log import log_context
from .domain import QuarterlyExitOptions

logger = logging.getLogger(__name__)

DB1B_LAST_QUARTER = cast(pd.Period, pd.Period("2025Q2", freq="Q"))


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
        raise ValueError(f"--download expects one {label} directory, not multiple paths.")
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
    available_end = end if end.ordinal <= DB1B_LAST_QUARTER.ordinal else DB1B_LAST_QUARTER
    if start.ordinal > available_end.ordinal:
        raise ValueError(
            "Quarterly DB1B is only available through 2025Q2. "
            "Use a start quarter no later than 2025Q2."
        )
    with log_context(service="ingestion", service_type="db1b"):
        if end.ordinal > DB1B_LAST_QUARTER.ordinal:
            logger.info(
                "Note: DB1B ended after 2025Q2; fare outcomes will stop there. "
                "Later T-100 operating quarters can still be included."
            )
        logger.info("Downloading DB1B %s to %s ...", start, available_end)
        db1b_ingestion.download_db1b(
            directory, start=str(start), end=str(available_end), session=session
        )


def download_t100_year(session: requests.Session, directory: Path, year: int) -> None:
    logger.info("Downloading T-100 %d ...", year)
    t100_ingestion.download_t100(directory, start=str(year), end=str(year), session=session)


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
    session.headers.update({"User-Agent": "EconResearch-ULCCExit/1.0 (BTS public-data download)"})
    with log_context(service="ingestion", service_type="t100"):
        for year in range(start.year, end.year + 1):
            for attempt in range(1, 4):
                try:
                    download_t100_year(session, t100_directory, year)
                    break
                except (requests.RequestException, RuntimeError) as exc:
                    if attempt == 3:
                        # Debug, because the raised error already shows the failure.
                        logger.debug("T-100 %d failed: %s", year, exc, exc_info=True)
                        raise RuntimeError(
                            f"Could not download T-100 {year} after 3 attempts: {exc}"
                        ) from exc
                    logger.info("T-100 %d attempt %d failed (%s); retrying ...", year, attempt, exc)
                    time.sleep(2**attempt)
    download_db1b(session, db1b_directory, start, end)
