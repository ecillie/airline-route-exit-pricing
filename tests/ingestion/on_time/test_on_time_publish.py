import logging
from pathlib import Path

import pytest
from test_on_time import FakeSession
from test_volume_storage import FakeFiles

from airline_research import storage
from airline_research.ingestion.run_all import IngestError, run_all
from airline_research.util.paths import on_time_volume_dir

MONTHS = ["2021-01", "2021-02", "2021-03"]


@pytest.fixture(autouse=True)
def fixed_clock_and_no_waits(monkeypatch):
    monkeypatch.setattr(
        "airline_research.ingestion.on_time.download._this_month", lambda: "2021-05"
    )
    monkeypatch.setattr("airline_research.ingestion.run_all.time.sleep", lambda seconds: None)


class FlakySession(FakeSession):
    """BTS with every month up to March 2021; ``failing`` fails that month's next requests."""

    def __init__(self, failing=None, **options):
        super().__init__(latest="2021-03", **options)
        self.failing: dict[str, int] = dict(failing or {})

    def get(self, url, **options):
        response = super().get(url, **options)
        period = self.asked[-1]
        if self.failing.get(period):
            self.failing[period] -= 1
            response.status_code = 503
        return response


def ingest(files, folder, session, **options):
    return run_all("on_time", raw_folder=folder, session=session, volume=files, **options)


def record_of(files, period):
    return storage.read_record(files, on_time_volume_dir(period))


def tamper(files, period):
    path = f"{on_time_volume_dir(period)}/record.json"
    files.stored[path] = files.stored[path].replace(
        record_of(files, period).sha256.encode(), b"0" * 64
    )


def test_each_month_is_uploaded_and_deleted_before_the_next_download(tmp_path):
    local: list[Path] = []
    left_behind: list[tuple[str, list[Path]]] = []

    class Files(FakeFiles):
        def upload(self, file_path, contents, *, overwrite):
            if file_path.endswith("data.parquet"):
                local.append(Path(contents.name))
            super().upload(file_path, contents, overwrite=overwrite)

    class Session(FlakySession):
        def get(self, url, **options):
            response = super().get(url, **options)
            left_behind.append((self.asked[-1], [path for path in local if path.exists()]))
            return response

    files = Files()

    fetched = ingest(files, tmp_path, Session())

    assert fetched == {"on_time": MONTHS}
    assert storage.published_periods(files, "on_time") == MONTHS
    assert len(local) == len(MONTHS)
    assert [paths for _, paths in left_behind] == [[]] * len(left_behind)
    assert list(tmp_path.iterdir()) == []


def test_a_rerun_after_a_failure_publishes_only_the_rest(tmp_path):
    files = FakeFiles()
    refusal = {"2021-02": (200, b"<html>Request refused</html>")}

    with pytest.raises(IngestError, match="without a zip"):
        ingest(files, tmp_path, FlakySession(answers=refusal))

    assert storage.published_periods(files, "on_time") == ["2021-01"]
    session = FlakySession()

    fetched = ingest(files, tmp_path, session)

    assert fetched == {"on_time": ["2021-02", "2021-03"]}
    assert "2021-01" not in session.asked
    assert storage.published_periods(files, "on_time") == MONTHS


@pytest.mark.parametrize("force", [False, True])
def test_a_published_month_is_replaced_only_when_forced(force, tmp_path):
    files = FakeFiles()
    ingest(files, tmp_path, FlakySession())
    sha256 = record_of(files, "2021-02").sha256
    tamper(files, "2021-02")

    fetched = ingest(files, tmp_path, FlakySession(), force=force)

    assert fetched == {"on_time": MONTHS if force else []}
    assert record_of(files, "2021-02").sha256 == (sha256 if force else "0" * 64)


@pytest.mark.parametrize("force", [False, True])
def test_a_retry_carries_on_from_the_month_that_failed(force, tmp_path, caplog):
    files = FakeFiles()
    if force:
        ingest(files, tmp_path, FlakySession())
    session = FlakySession(failing={"2021-02": 1})
    caplog.set_level(logging.INFO, logger="airline_research.ingestion.run_all")
    caplog.clear()

    fetched = ingest(files, tmp_path, session, force=force)

    assert fetched == {"on_time": MONTHS}
    assert session.asked.count("2021-01") == 1
    assert "3 downloaded, 0 reused" in caplog.messages
