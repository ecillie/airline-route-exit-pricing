import hashlib

import pandas as pd
import pytest
import requests

from airline_research.ingestion import jet_fuel
from airline_research.ingestion.common.manifest import read_manifest

MONTHS = [f"{year}-{month:02d}-01" for year in (2021, 2022, 2023) for month in range(1, 13)]
WANTED = MONTHS[9:]


def body(series="WPU057203", dates=("2021-09-01", *WANTED, "2024-01-01")):
    rows = [f"{day},{200 + i}.125" for i, day in enumerate(dates)]
    return "\n".join([f"observation_date,{series}_20261225", *rows]) + "\n"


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


def test_saves_the_27_months_with_a_manifest_entry(tmp_path):
    session = FakeSession(body())

    assert jet_fuel.download_jet_fuel(tmp_path, session=session) == ["jet_fuel"]

    frame = jet_fuel.read_jet_fuel(tmp_path)
    assert list(frame.columns) == ["observation_date", "jet_fuel_price"]
    assert frame["observation_date"].to_list() == [pd.Timestamp(day) for day in WANTED]
    assert frame["jet_fuel_price"].to_list() == [200 + i + 0.125 for i in range(1, 28)]
    assert sorted(snapshot(tmp_path)) == ["jet_fuel.parquet", "manifest.json"]
    record = read_manifest(tmp_path)["jet_fuel"]
    assert record.rows == 27
    assert record.url == session.urls[0]
    assert session.urls[0].endswith("?id=WPU057203")
    assert record.source_sha256 == hashlib.sha256(session.text.encode()).hexdigest()


def test_a_recorded_file_is_not_fetched_twice(tmp_path):
    jet_fuel.download_jet_fuel(tmp_path, session=FakeSession(body()))
    again = FakeSession(body())

    assert jet_fuel.download_jet_fuel(tmp_path, session=again) == []
    assert again.urls == []


@pytest.mark.parametrize(
    "session",
    [
        FakeSession("<html><body>Access denied</body></html>"),
        FakeSession("", status=404),
        FakeSession(body(series="WPU0572")),
        FakeSession(body(dates=WANTED[:-1])),
        FakeSession(body(dates=(*WANTED, WANTED[-1]))),
        FakeSession(body().replace("205.125", ".")),
    ],
    ids=["web-page", "http-error", "series", "short", "duplicate", "blank"],
)
def test_a_wrong_response_leaves_the_earlier_download_unchanged(tmp_path, session):
    jet_fuel.download_jet_fuel(tmp_path, session=FakeSession(body()))
    # A damaged file is what makes the next call fetch again.
    (tmp_path / "jet_fuel.parquet").write_bytes(b"damaged")
    before = snapshot(tmp_path)

    with pytest.raises((ValueError, requests.HTTPError)):
        jet_fuel.download_jet_fuel(tmp_path, session=session)

    assert session.urls
    assert snapshot(tmp_path) == before


def test_reading_before_any_download_names_the_command(tmp_path):
    with pytest.raises(ValueError, match="ingest --only jet_fuel"):
        jet_fuel.read_jet_fuel(tmp_path)
