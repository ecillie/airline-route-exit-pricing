import hashlib
import zipfile
from pathlib import Path

import pyarrow as pa
import pytest

from airline_research.ingestion.common.ingest import (
    http_get_to_file,
    ingest_periods,
    single_csv_member,
)
from airline_research.ingestion.common.manifest import read_manifest

SCHEMA = pa.schema([("id", pa.int64()), ("carrier", pa.string())])


def write_zip(path: Path, members: dict[str, str]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in members.items():
            archive.writestr(name, text)


class Fetcher:
    def __init__(self, bad: dict[str, dict[str, str]] | None = None, fail_on: str | None = None):
        self.calls: list[str] = []
        self.bad = bad or {}
        self.fail_on = fail_on

    def __call__(self, period: str, zip_path: Path) -> str:
        self.calls.append(period)
        if period == self.fail_on:
            raise OSError("network down")
        members = self.bad.get(period, {f"{period}.csv": "id,carrier\n1,NK\n2,F9\n"})
        write_zip(zip_path, members)
        return f"https://example.test/{period}.zip"


def leftovers(target: Path) -> list[str]:
    return sorted(p.name for p in target.iterdir() if p.name.startswith(".stage-"))


def test_fetches_records_and_cleans_up(tmp_path):
    fetcher = Fetcher()

    fetched = ingest_periods(tmp_path, ["2021Q1", "2021Q2"], schema=SCHEMA, fetch=fetcher)

    manifest = read_manifest(tmp_path)
    assert fetched == ["2021Q1", "2021Q2"]
    assert sorted(manifest) == ["2021Q1", "2021Q2"]
    assert manifest["2021Q1"].rows == 2
    assert manifest["2021Q1"].url == "https://example.test/2021Q1.zip"
    assert sorted(p.name for p in tmp_path.iterdir() if p.name != "manifest.json") == [
        "2021Q1.parquet",
        "2021Q2.parquet",
    ]
    assert leftovers(tmp_path) == []


def test_records_the_sha256_of_the_downloaded_zip(tmp_path):
    digests = {}

    def fetch(period: str, zip_path: Path) -> str:
        url = Fetcher()(period, zip_path)
        digests[period] = hashlib.sha256(zip_path.read_bytes()).hexdigest()
        return url

    ingest_periods(tmp_path, ["2021Q1", "2021Q2"], schema=SCHEMA, fetch=fetch)

    manifest = read_manifest(tmp_path)
    assert {period: record.source_sha256 for period, record in manifest.items()} == digests


def test_skips_periods_already_in_manifest(tmp_path):
    ingest_periods(tmp_path, ["2021Q1"], schema=SCHEMA, fetch=Fetcher())
    second = Fetcher()

    fetched = ingest_periods(tmp_path, ["2021Q1", "2021Q2"], schema=SCHEMA, fetch=second)

    assert fetched == ["2021Q2"]
    assert second.calls == ["2021Q2"]


def test_nothing_missing_creates_nothing(tmp_path):
    target = tmp_path / "absent"
    ingest_periods(tmp_path, ["2021Q1"], schema=SCHEMA, fetch=Fetcher())
    fetcher = Fetcher()

    assert ingest_periods(tmp_path, ["2021Q1"], schema=SCHEMA, fetch=fetcher) == []
    assert ingest_periods(target, [], schema=SCHEMA, fetch=fetcher) == []
    assert fetcher.calls == []
    assert not target.exists()


def test_fetch_failure_keeps_earlier_periods_and_leaves_no_trace(tmp_path):
    with pytest.raises(OSError, match="network down"):
        ingest_periods(
            tmp_path, ["2021Q1", "2021Q2"], schema=SCHEMA, fetch=Fetcher(fail_on="2021Q2")
        )

    assert sorted(read_manifest(tmp_path)) == ["2021Q1"]
    assert (tmp_path / "2021Q1.parquet").is_file()
    assert not (tmp_path / "2021Q2.parquet").exists()
    assert leftovers(tmp_path) == []


def test_conversion_failure_records_nothing_for_that_period(tmp_path):
    fetcher = Fetcher(bad={"2021Q2": {"2021Q2.csv": "id,carrier\nnot-a-number,NK\n"}})

    with pytest.raises(Exception):  # noqa: B017 - the converter's error type is not part of this contract
        ingest_periods(tmp_path, ["2021Q1", "2021Q2"], schema=SCHEMA, fetch=fetcher)

    assert sorted(read_manifest(tmp_path)) == ["2021Q1"]
    assert not (tmp_path / "2021Q2.parquet").exists()
    assert leftovers(tmp_path) == []


def test_member_failure_records_nothing(tmp_path):
    fetcher = Fetcher(bad={"2021Q1": {"a.csv": "id,carrier\n1,NK\n", "b.csv": "id,carrier\n"}})

    with pytest.raises(ValueError, match="one .csv member"):
        ingest_periods(tmp_path, ["2021Q1"], schema=SCHEMA, fetch=fetcher)

    assert read_manifest(tmp_path) == {}
    assert not (tmp_path / "2021Q1.parquet").exists()
    assert leftovers(tmp_path) == []


def test_member_callable_and_ignore_columns_are_passed_through(tmp_path):
    fetcher = Fetcher(
        bad={"2021Q1": {"a.csv": "id,carrier\n9,XX\n", "b.csv": "id,carrier,\n1,NK,\n"}}
    )

    ingest_periods(
        tmp_path,
        ["2021Q1"],
        schema=SCHEMA,
        fetch=fetcher,
        member=lambda _zip: "b.csv",
        ignore_columns=("",),
    )

    assert read_manifest(tmp_path)["2021Q1"].rows == 1


def test_single_csv_member_requires_exactly_one(tmp_path):
    one = tmp_path / "one.zip"
    write_zip(one, {"X.CSV": "a\n", "readme.html": ""})
    two = tmp_path / "two.zip"
    write_zip(two, {"a.csv": "a\n", "b.csv": "b\n"})

    assert single_csv_member(one) == "X.CSV"
    with pytest.raises(ValueError, match="one .csv member"):
        single_csv_member(two)


class Response:
    def __init__(self, body: bytes, status_ok: bool = True):
        self.body = body
        self.status_ok = status_ok

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if not self.status_ok:
            raise RuntimeError("404")

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            yield self.body[i : i + size]


class Session:
    def __init__(self, response: Response):
        self.response = response
        self.kwargs: dict = {}

    def get(self, url, **kwargs):
        self.kwargs = kwargs
        return self.response


def test_http_get_to_file_streams_body(tmp_path):
    destination = tmp_path / "x.zip"
    session = Session(Response(b"abc" * 1_000_000))

    http_get_to_file(session, "https://example.test/x.zip", destination)  # ty: ignore[invalid-argument-type]

    assert destination.read_bytes() == b"abc" * 1_000_000
    assert session.kwargs == {"stream": True, "timeout": (30, 1800)}


def test_http_get_to_file_raises_before_writing_on_error_status(tmp_path):
    destination = tmp_path / "x.zip"
    session = Session(Response(b"error page", status_ok=False))

    with pytest.raises(RuntimeError):
        http_get_to_file(session, "https://example.test/x.zip", destination)  # ty: ignore[invalid-argument-type]

    assert not destination.exists()
