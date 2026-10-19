"""Legacy download adapters preserve partial command arguments."""

import argparse
from pathlib import Path

import pandas as pd
import pytest
import requests

from airline_research.route_exits import download as monthly_download
from airline_research.ulcc import download as quarterly_download


@pytest.fixture
def marketing_download_case(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[argparse.Namespace, list[tuple[int, int]]]:
    requested: list[tuple[int, int]] = []

    def record_month(
        session: requests.Session, directory: Path, year: int, month: int
    ) -> None:
        assert directory == tmp_path.joinpath("marketing")
        requested.append((year, month))

    monkeypatch.setattr(monthly_download, "download_marketing_month", record_month)
    args = argparse.Namespace(
        t100=(),
        marketing_data=tmp_path.joinpath("marketing"),
        start_month="2021-12",
        end_month="2022-02",
    )
    return args, requested


def test_marketing_download_accepts_partial_namespace_across_years(
    marketing_download_case: tuple[argparse.Namespace, list[tuple[int, int]]],
) -> None:
    args, requested = marketing_download_case
    monthly_download.ensure_marketing_data(args)

    assert set(requested) == {(2021, 12), (2022, 1), (2022, 2)}
    assert len(requested) == 3


@pytest.fixture
def quarterly_download_case(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[argparse.Namespace, list[int], list[tuple[str, str]]]:
    requested_years: list[int] = []
    requested_quarters: list[tuple[str, str]] = []

    def record_t100(session: requests.Session, directory: Path, year: int) -> None:
        assert directory == tmp_path.joinpath("t100")
        requested_years.append(year)

    def record_db1b(
        session: requests.Session,
        directory: Path,
        start: pd.Period,
        end: pd.Period,
    ) -> None:
        assert directory == tmp_path.joinpath("db1b")
        requested_quarters.append((str(start), str(end)))

    monkeypatch.setattr(quarterly_download, "download_t100_year", record_t100)
    monkeypatch.setattr(quarterly_download, "download_db1b", record_db1b)
    args = argparse.Namespace(
        t100=(str(tmp_path.joinpath("t100")),),
        db1b=(str(tmp_path.joinpath("db1b")),),
        start_quarter="2021Q4",
        end_quarter="2022Q1",
    )
    return args, requested_years, requested_quarters


def test_quarterly_download_accepts_partial_namespace_across_years(
    quarterly_download_case: tuple[
        argparse.Namespace, list[int], list[tuple[str, str]]
    ],
) -> None:
    args, requested_years, requested_quarters = quarterly_download_case
    quarterly_download.download_inputs(args)

    assert requested_years == [2021, 2022]
    assert requested_quarters == [("2021Q4", "2022Q1")]
