import hashlib

import pandas as pd
import pytest
import requests

from airline_research.ingestion import gdp
from airline_research.ingestion.common.manifest import read_manifest

QUARTERS = [f"{year}-{month:02d}-01" for year in (2021, 2022, 2023) for month in (1, 4, 7, 10)]
WANTED = QUARTERS[2:]


def body(stamp="20251201", series="GDP", dates=("2021-01-01", *QUARTERS[1:], "2024-01-01")):
    rows = [f"{day},{1000 + i}.5" for i, day in enumerate(dates)]
    return "\n".join([f"observation_date,{series}_{stamp}", *rows]) + "\n"


class FakeSession:
    def __init__(self, text: str, status: int = 200):
        self.text = text
        self.status = status
        self.urls: list[str] = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        response = requests.Response()
        response.status_code = self.status
        response._content = self.text.encode()
        response.encoding = "utf-8"
        return response


def snapshot(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def test_saves_the_ten_quarters_with_a_manifest_entry(tmp_path):
    session = FakeSession(body())

    assert gdp.download_gdp(tmp_path, session=session) == ["gdp"]

    frame = gdp.read_gdp(tmp_path)
    assert list(frame.columns) == ["observation_date", "gdp"]
    assert frame["observation_date"].to_list() == [pd.Timestamp(day) for day in WANTED]
    assert frame["gdp"].to_list() == [1000 + i + 0.5 for i in range(2, 12)]
    assert sorted(snapshot(tmp_path)) == ["gdp.parquet", "manifest.json"]
    record = read_manifest(tmp_path)["gdp"]
    assert record.rows == 10
    assert record.url == session.urls[0]
    assert session.urls[0].endswith("?id=GDP&vintage_date=2025-12-01")
    assert record.source_sha256 == hashlib.sha256(session.text.encode()).hexdigest()


def test_another_date_is_asked_for_and_replaces_the_recorded_one(tmp_path):
    gdp.download_gdp(tmp_path, session=FakeSession(body()))
    other = FakeSession(body(stamp="20240215"))

    assert gdp.download_gdp(tmp_path, as_of="2024-02-15", session=other) == ["gdp"]
    assert other.urls[0].endswith("vintage_date=2024-02-15")
    assert read_manifest(tmp_path)["gdp"].url == other.urls[0]


def test_the_same_date_is_not_fetched_twice(tmp_path):
    gdp.download_gdp(tmp_path, session=FakeSession(body()))
    again = FakeSession(body())

    assert gdp.download_gdp(tmp_path, session=again) == []
    assert again.urls == []


@pytest.mark.parametrize(
    "session",
    [
        FakeSession("<html><body>Access denied</body></html>"),
        FakeSession("", status=404),
        FakeSession(body(series="GDPC1", stamp="20240215")),
        # ALFRED answers a date it cannot serve with today's values.
        FakeSession(body(stamp="20261225")),
        FakeSession(body(stamp="20240215", dates=QUARTERS[:-1])),
        FakeSession(body(stamp="20240215", dates=(*QUARTERS, QUARTERS[-1]))),
        FakeSession(body(stamp="20240215").replace("1005.5", ".")),
    ],
    ids=["web-page", "http-error", "series", "vintage", "short", "duplicate", "blank"],
)
def test_a_wrong_response_leaves_the_earlier_download_unchanged(tmp_path, session):
    gdp.download_gdp(tmp_path, session=FakeSession(body()))
    before = snapshot(tmp_path)

    with pytest.raises((ValueError, requests.HTTPError)):
        gdp.download_gdp(tmp_path, as_of="2024-02-15", session=session)

    assert snapshot(tmp_path) == before


def test_reading_before_any_download_names_the_command(tmp_path):
    with pytest.raises(ValueError, match="ingest --only gdp"):
        gdp.read_gdp(tmp_path)
