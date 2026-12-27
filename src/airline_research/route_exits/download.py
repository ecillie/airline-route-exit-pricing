import argparse
import logging
import time
from pathlib import Path

import pandas as pd
import requests

from ..ingestion import on_time as on_time_ingestion
from ..ingestion.common.manifest import read_manifest
from ..util.log import log_context
from .domain import MonthlyExitOptions

logger = logging.getLogger(__name__)


def download_marketing_month(
    session: requests.Session, directory: Path, year: int, month: int
) -> None:
    period = f"{year}-{month:02d}"
    on_time_ingestion.download_on_time(directory, start=period, end=period, session=session)


def _inferred_year_range(
    options: MonthlyExitOptions,
) -> tuple[int, int]:
    if options.start_month and options.end_month:
        return (
            int(pd.Period(options.start_month, freq="M").year),
            int(pd.Period(options.end_month, freq="M").year),
        )
    t100_years = [
        int(year) for value in options.t100 for year in read_manifest(Path(value).expanduser())
    ]
    if not t100_years:
        raise ValueError("Could not infer years; provide --start-month and --end-month.")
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
    session = requests.Session()
    session.headers.update({"User-Agent": "EconResearch-CarrierExit/1.0 (BTS public data)"})
    with log_context(service="ingestion", service_type="on_time"):
        for period in pd.period_range(first_period, last_period, freq="M"):
            for attempt in range(1, 4):
                try:
                    download_marketing_month(
                        session, options.marketing_data, period.year, period.month
                    )
                    break
                except (requests.RequestException, RuntimeError) as exc:
                    if attempt == 3:
                        # Debug, because the raised error already shows the failure.
                        logger.debug("Marketing data for %s failed: %s", period, exc, exc_info=True)
                        raise RuntimeError(
                            f"Could not download marketing data for {period}: {exc}"
                        ) from exc
                    logger.info(
                        "Download of %s attempt %d failed (%s); retrying ...", period, attempt, exc
                    )
                    time.sleep(2**attempt)
