"""Download public BTS files used by the business-model spectrum pipeline."""

import argparse
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

import requests

from ..ingestion import db1b as db1b_ingestion
from ..ingestion import on_time as on_time_ingestion
from ..ingestion import t100 as t100_ingestion
from ..ingestion.common.bts import (
    normalize_column_name,
)
from ..ingestion.common.form_catalog import form_specs
from .downloading.domain import download_options_from_namespace
from .downloading.use_cases import (
    DownloadDependencies,
    run_business_model_collection,
)
from .raw_download import BTS_FORM_URL as BTS_FORM_URL
from .raw_download import (
    archive_columns,
    download_raw_form_archive,
    form_payload,
)
from .raw_download import (
    archive_has_required_columns as raw_archive_has_required_columns,
)


@dataclass(slots=True, frozen=True)
class DownloadSpec:
    key: "str"
    form_code: "str"
    table_parameter: "str"
    subdirectory: "str"
    filename: "str"
    fields: "tuple[str, ...]"
    required_aliases: "tuple[tuple[str, ...], ...]"
    monthly: "bool" = False


SPECS = MappingProxyType(
    {
        spec.key: DownloadSpec(
            key=spec.key,
            form_code=spec.form_code,
            table_parameter=spec.table_parameter,
            subdirectory=spec.subdirectory,
            filename=spec.filename,
            fields=spec.fields,
            required_aliases=spec.required_aliases,
            monthly=spec.monthly,
        )
        for spec in form_specs()
    }
)


def _archive_columns(path: Path) -> set[str]:
    return archive_columns(path)


def archive_has_required_columns(path: Path, spec: DownloadSpec) -> bool:
    return raw_archive_has_required_columns(path, spec)


def _payload(spec: DownloadSpec, *, year: int, period: str) -> dict[str, str]:
    return form_payload(spec, year=year, period=period)


@dataclass(slots=True, frozen=True)
class FormArchiveFetch:
    session: requests.Session
    spec: DownloadSpec
    year: int
    month: int | None

    def __call__(self, destination: Path) -> None:
        download_raw_form_archive(
            self.session,
            self.spec,
            destination,
            year=self.year,
            month=self.month,
            force=True,
        )


def download_form_archive(
    session: requests.Session,
    spec: DownloadSpec,
    destination: Path,
    *,
    year: int,
    month: int | None = None,
    force: bool = False,
) -> str:
    from ..ingestion.common.gathering.cache import cached, columns, ensure, managed

    if managed(destination):
        reused = cached(destination) and not force
        fetch = FormArchiveFetch(session=session, spec=spec, year=year, month=month)
        ensure(destination, force=force, fetch=fetch)
        available = {normalize_column_name(c) for c in columns(destination)}
        if not all(
            any(normalize_column_name(alias) in available for alias in aliases)
            for aliases in spec.required_aliases
        ):
            raise RuntimeError(f"Parquet source lacks columns required for {spec.key}")
        return "reused" if reused else "downloaded"
    return download_raw_form_archive(
        session, spec, destination, year=year, month=month, force=force
    )


def download_db1b_quarter(
    session: requests.Session,
    folder: Path,
    *,
    year: int,
    quarter: int,
    force: bool = False,
) -> str:
    period = f"{year}Q{quarter}"
    if force:
        (folder / f"{period}.parquet").unlink(missing_ok=True)
    fetched = db1b_ingestion.download_db1b(folder, start=period, end=period, session=session)
    return "downloaded" if fetched else "reused"


def download_t100_year(
    session: requests.Session, folder: Path, *, year: int, force: bool = False
) -> str:
    if force:
        (folder / f"{year}.parquet").unlink(missing_ok=True)
    fetched = t100_ingestion.download_t100(folder, start=str(year), end=str(year), session=session)
    return "downloaded" if fetched else "reused"


def download_on_time_month(
    session: requests.Session, folder: Path, *, year: int, month: int, force: bool = False
) -> str:
    period = f"{year}-{month:02d}"
    if force:
        (folder / f"{period}.parquet").unlink(missing_ok=True)
    fetched = on_time_ingestion.download_on_time(folder, start=period, end=period, session=session)
    return "downloaded" if fetched else "reused"


@dataclass(slots=True, frozen=True)
class OnTimeDownloadAction:
    session: requests.Session
    folder: Path
    year: int
    month: int
    force: bool

    def __call__(self) -> str:
        return download_on_time_month(
            self.session, self.folder, year=self.year, month=self.month, force=self.force
        )


@dataclass(slots=True, frozen=True)
class T100DownloadAction:
    session: requests.Session
    folder: Path
    year: int
    force: bool

    def __call__(self) -> str:
        return download_t100_year(self.session, self.folder, year=self.year, force=self.force)


@dataclass(slots=True, frozen=True)
class Db1bDownloadAction:
    session: requests.Session
    folder: Path
    year: int
    quarter: int
    force: bool

    def __call__(self) -> str:
        return download_db1b_quarter(
            self.session,
            self.folder,
            year=self.year,
            quarter=self.quarter,
            force=self.force,
        )


@dataclass(slots=True, frozen=True)
class FormDownloadAction:
    session: requests.Session
    spec: DownloadSpec
    destination: Path
    year: int
    month: int | None
    force: bool

    def __call__(self) -> str:
        return download_form_archive(
            self.session,
            self.spec,
            self.destination,
            year=self.year,
            month=self.month,
            force=self.force,
        )


def _attempt(action: Callable[[], str], description: str) -> str:
    for attempt in range(1, 4):
        try:
            result = action()
            break
        except (requests.RequestException, RuntimeError) as exc:
            if attempt == 3:
                raise RuntimeError(f"Could not download {description}: {exc}") from exc
            print(f"{description}: attempt {attempt} failed; retrying ...", flush=True)
            time.sleep(2**attempt)
    return result


def collect(
    *,
    root: Path,
    start_year: int,
    end_year: int,
    datasets: Iterable[str],
    force: bool = False,
) -> dict[str, int]:
    if end_year < start_year:
        raise ValueError("end year must not precede start year")
    requested = list(dict.fromkeys(datasets))
    invalid = set(requested) - ({"db1b", "t100", "on_time"} | set(SPECS))
    if invalid:
        raise ValueError(f"Unknown datasets: {sorted(invalid)}")
    session = requests.Session()
    session.headers.update(
        {"User-Agent": "EconResearch-AirlineBusinessModel/1.0 (BTS public-data download)"}
    )
    counts = {"downloaded": 0, "reused": 0}

    for key in requested:
        if key == "db1b":
            directory = root / "db1b"
            for year in range(start_year, end_year + 1):
                for quarter in range(1, 5):
                    description = f"DB1B {year}Q{quarter}"
                    status = _attempt(
                        Db1bDownloadAction(
                            session=session,
                            folder=directory,
                            year=year,
                            quarter=quarter,
                            force=force,
                        ),
                        description,
                    )
                    counts[status] += 1
                    print(f"{status.capitalize()} {description}: {directory}")
            continue

        if key == "t100":
            directory = root / "t100"
            for year in range(start_year, end_year + 1):
                description = f"t100 {year}"
                status = _attempt(
                    T100DownloadAction(session=session, folder=directory, year=year, force=force),
                    description,
                )
                counts[status] += 1
                print(f"{status.capitalize()} {description}: {directory}")
            continue

        if key == "on_time":
            directory = root / "on_time"
            for year in range(start_year, end_year + 1):
                for month in range(1, 13):
                    description = f"on_time {year}-{month:02d}"
                    status = _attempt(
                        OnTimeDownloadAction(
                            session=session, folder=directory, year=year, month=month, force=force
                        ),
                        description,
                    )
                    counts[status] += 1
                    print(f"{status.capitalize()} {description}: {directory}")
            continue

        spec = SPECS[key]
        directory = root / spec.subdirectory
        for year in range(start_year, end_year + 1):
            months: Sequence[int | None] = range(1, 13) if spec.monthly else (None,)
            for month in months:
                destination = directory / spec.filename.format(year=year, month=month)
                description = f"{key} {year}" + (f"-{month:02d}" if month else "")
                status = _attempt(
                    FormDownloadAction(
                        session=session,
                        spec=spec,
                        destination=destination,
                        year=year,
                        month=month,
                        force=force,
                    ),
                    description,
                )
                counts[status] += 1
                print(f"{status.capitalize()} {description}: {destination}")
    return counts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Download the BTS T-100, DB1B, on-time, and Form 41 files needed "
            "for the airline business-model spectrum."
        )
    )
    parser.add_argument("--start-year", type=int, required=True)
    parser.add_argument("--end-year", type=int, required=True)
    parser.add_argument(
        "--datasets",
        nargs="+",
        choices=["t100", "db1b", "on_time", "p12", "p6", "p10", "b43"],
        default=["t100", "db1b", "on_time", "p12", "p6", "p10", "b43"],
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("data/raw"),
        help="Raw-data root (default: data/raw).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download even when an existing archive passes validation.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    options = download_options_from_namespace(build_parser().parse_args(argv))
    counts = run_business_model_collection(
        options,
        DownloadDependencies(collect=collect),
    )
    print(f"Collection complete: {counts['downloaded']} downloaded, {counts['reused']} reused.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        FileNotFoundError,
        ValueError,
        RuntimeError,
        requests.RequestException,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
