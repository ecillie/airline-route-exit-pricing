import io
import json
import re
import traceback
import zipfile
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from airline_research.ingestion import (
    airports,
    b43,
    custom,
    db1b,
    p6,
    p10,
    p12,
    t100,
    t100_mark,
)
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.on_time.schema import MARKETING_SCHEMA
from airline_research.ingestion.run_all import IngestError, run_all
from airline_research.util import log

ORDER = [
    "on_time",
    "t100",
    "t100_mark",
    "db1b",
    "p12",
    "p6",
    "p10",
    "b43",
    "airports",
    "gdp",
    "jet_fuel",
    "custom",
]
SCHEMAS = {
    "on_time": MARKETING_SCHEMA,
    "t100": t100.T100_SCHEMA,
    "t100_mark": t100_mark.T100_MARK_SCHEMA,
    "db1b": db1b.DB1B_SCHEMA,
    "p12": p12.P12_SCHEMA,
    "p6": p6.P6_SCHEMA,
    "p10": p10.P10_SCHEMA,
    "b43": b43.B43_SCHEMA,
    "airports": airports.MASTER_SCHEMA,
}
FRED_SOURCES = {"GDP": "gdp", "WPU057203": "jet_fuel"}
SOURCES = [*SCHEMAS, *FRED_SOURCES.values()]
FORM_CODES = {
    "FIM": "t100",
    "FIL": "t100_mark",
    "FMI": "p12",
    "FME": "p6",
    "GDF": "p10",
    "GEH": "b43",
    "FLL": "airports",
}
YEARS = ["2021", "2022", "2023", "2024", "2025"]
PERIODS = {
    "on_time": [f"{year}-{month:02d}" for year in YEARS for month in range(1, 13)],
    "t100": YEARS,
    "t100_mark": YEARS[:3],
    "db1b": [f"{year}Q{q}" for year in YEARS for q in range(1, 5)][:-2],
    "p12": YEARS,
    "p6": YEARS,
    "p10": YEARS,
    "b43": YEARS,
    "airports": ["master"],
    "gdp": ["gdp"],
    "jet_fuel": ["jet_fuel"],
    "custom": ["airport_cbd_distances"],
}
FORM_PAGE = "".join(
    f'<input type="hidden" name="{name}" value="x" />'
    for name in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION")
)


def fred_csv(url: str) -> str:
    """FRED's answer for a series address: one value on the first day of each month asked about."""
    query = parse_qs(urlsplit(url).query)
    series = query["id"][0]
    stamp = query.get("vintage_date", ["2026-12-01"])[0].replace("-", "")
    months = [f"{year}-{month:02d}-01" for year in (2021, 2022, 2023) for month in range(1, 13)]
    return "".join([f"observation_date,{series}_{stamp}\n", *(f"{day},1.0\n" for day in months)])


def make_zip(source: str) -> bytes:
    """A one-row archive of empty cells under the source's real header."""
    names = list(SCHEMAS[source].names)
    # DB1B and On-Time rows end in a comma, which reads as an unnamed column.
    if source in ("db1b", "on_time"):
        names.append("")
    csv = ",".join(names) + "\n" + "," * (len(names) - 1) + "\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"{source}.csv", csv)
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, body: bytes = b"", text: str = "", url: str = "", status_code: int = 200):
        self.status_code = status_code
        self.body = body
        self.text = text
        self.content = text.encode()
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        return None

    def iter_content(self, size):
        yield self.body


class FakeSession:
    """Serve every source; ``ran`` lists the source of each archive requested.

    ``errors`` maps a source to the outcomes of its next archive requests: an exception to
    raise, bytes to serve as the body, or None to serve the archive.
    """

    def __init__(self, errors: dict[str, list[BaseException | bytes | None]] | None = None):
        self.headers: dict[str, str] = {}
        self.ran: list[str] = []
        self.errors = errors or {}

    def get(self, url, **kwargs):
        if "On_Time_Marketing" in url:
            # BTS has published up to December 2025.
            if int(re.search(r"_(\d{4})_\d+\.zip$", url)[1]) > 2025:
                return FakeResponse(status_code=404)
            return self._archive("on_time")
        if "DB1BMarket_" in url:
            return self._archive("db1b")
        if "alfredgraph" in url:
            source = FRED_SOURCES[parse_qs(urlsplit(url).query)["id"][0]]
            self.ran.append(source)
            return FakeResponse(text=fred_csv(url))
        return FakeResponse(text=FORM_PAGE, url=url + "?landing")

    def post(self, url, **kwargs):
        return self._archive(FORM_CODES[kwargs["params"]["gnoyr_VQ"]])

    def _archive(self, source):
        self.ran.append(source)
        if outcomes := self.errors.get(source):
            outcome = outcomes.pop(0)
            if isinstance(outcome, bytes):
                return FakeResponse(body=outcome)
            if outcome is not None:
                raise outcome
        return FakeResponse(body=make_zip(source))


def write_cbd_csv(raw_folder):
    folder = raw_folder / "custom"
    folder.mkdir(parents=True)
    header = ",".join(custom.CBD_SCHEMA.names)
    row = "AA,American,2021,DFW,1.0,10.0,21.3,note,Dallas,driving,https://example.org"
    (folder / "airport_cbd_distances.csv").write_text(f"{header}\n{row}\n")


def terminal_lines(capsys) -> list[str]:
    """What the terminal showed since the last read, without the times."""
    captured = capsys.readouterr()
    assert captured.out == ""
    return [line.split(" ", 1)[1] for line in captured.err.splitlines()]


@pytest.fixture(autouse=True)
def this_month(monkeypatch):
    monkeypatch.setattr(
        "airline_research.ingestion.on_time.download._this_month", lambda: "2026-02"
    )


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    """Record the retry waits instead of sleeping."""
    seconds: list[float] = []
    monkeypatch.setattr("airline_research.ingestion.run_all.time.sleep", seconds.append)
    return seconds


def test_full_run_fills_every_source_folder_in_order(tmp_path, monkeypatch):
    write_cbd_csv(tmp_path)
    session = FakeSession()
    real_ingest = custom.ingest_custom

    def logged_ingest(csv_path, folder):
        session.ran.append("custom")
        return real_ingest(csv_path, folder)

    monkeypatch.setattr(custom, "ingest_custom", logged_ingest)

    fetched = run_all(raw_folder=tmp_path, session=session)

    assert list(dict.fromkeys(session.ran)) == ORDER
    assert fetched == PERIODS
    for name, periods in PERIODS.items():
        folder = tmp_path / name
        assert sorted(read_manifest(folder)) == periods
        assert all((folder / f"{period}.parquet").is_file() for period in periods)


def test_second_run_returns_empty_lists_except_custom(tmp_path):
    write_cbd_csv(tmp_path)
    run_all(raw_folder=tmp_path, session=FakeSession())
    second = FakeSession()

    fetched = run_all(raw_folder=tmp_path, session=second)

    assert fetched == {**{name: [] for name in ORDER}, "custom": PERIODS["custom"]}
    assert second.ran == []


@pytest.mark.parametrize("source", ORDER)
def test_named_source_runs_alone(tmp_path, source):
    if source == "custom":
        write_cbd_csv(tmp_path)
    session = FakeSession()

    fetched = run_all(source, raw_folder=tmp_path, session=session)

    assert fetched == {source: PERIODS[source]}
    assert set(session.ran) == ({source} - {"custom"})
    assert [path.name for path in tmp_path.iterdir()] == [source]


@pytest.mark.parametrize(
    ("years", "periods"),
    [
        ({"start_year": 2025}, PERIODS["on_time"][-12:]),
        ({"start_year": 2025, "end_year": 2026}, PERIODS["on_time"][-12:]),
        ({"end_year": 2021}, PERIODS["on_time"][:12]),
    ],
    ids=["start", "end-unpublished", "end"],
)
@pytest.mark.parametrize("force", [False, True], ids=["plain", "forced"])
def test_on_time_years_stop_at_the_newest_published_month(tmp_path, years, periods, force):
    fetched = run_all("on_time", raw_folder=tmp_path, session=FakeSession(), force=force, **years)

    assert fetched == {"on_time": periods}
    assert sorted(read_manifest(tmp_path / "on_time")) == periods


def test_forced_on_time_run_downloads_every_published_month_again(tmp_path):
    run_all("on_time", raw_folder=tmp_path, session=FakeSession())

    fetched = run_all("on_time", raw_folder=tmp_path, session=FakeSession(), force=True)

    assert fetched == {"on_time": PERIODS["on_time"]}


def test_unknown_source_is_named_and_nothing_runs(tmp_path):
    session = FakeSession()

    with pytest.raises(ValueError, match="'p99'"):
        run_all("p99", raw_folder=tmp_path, session=session)

    assert session.ran == []
    assert list(tmp_path.iterdir()) == []


def test_default_raw_folder_is_raw_dir(tmp_path, monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.run_all.raw_dir", lambda: tmp_path)

    run_all("p12", session=FakeSession())

    assert (tmp_path / "p12" / "2021.parquet").is_file()


@pytest.mark.parametrize("error", [requests.ConnectionError("reset"), RuntimeError("not a zip")])
def test_retryable_error_gets_three_attempts(tmp_path, waits, capsys, error):
    session = FakeSession({"p12": [error, error]})

    fetched = run_all("p12", raw_folder=tmp_path, session=session)

    assert fetched == {"p12": YEARS}
    assert waits == [2, 4]
    lines = terminal_lines(capsys)
    assert len(lines) == 3
    assert lines[0].startswith("INFO ingestion/p12  attempt 1 failed") and str(error) in lines[0]
    assert lines[1].startswith("INFO ingestion/p12  attempt 2 failed")
    assert lines[2] == "INFO ingestion/p12  5 downloaded, 0 reused"


def test_exhausted_source_is_reported_after_the_others_run(tmp_path, waits):
    write_cbd_csv(tmp_path)
    errors = [requests.HTTPError("503 refused") for _ in range(4)]
    session = FakeSession({"p6": list(errors)})

    with pytest.raises(IngestError) as raised:
        run_all(raw_folder=tmp_path, session=session)

    assert session.ran.count("p6") == 3
    assert waits == [2, 4]
    assert raised.value.failures == {"p6": errors[2]}
    assert raised.value.fetched == {name: PERIODS[name] for name in ORDER if name != "p6"}
    assert "p6 (HTTPError: 503 refused)" in str(raised.value)


def test_web_page_instead_of_zip_gets_three_attempts(tmp_path, waits):
    session = FakeSession({"db1b": [b"<html>Service unavailable</html>"] * 3})

    with pytest.raises(IngestError) as raised:
        run_all("db1b", raw_folder=tmp_path, session=session)

    assert isinstance(raised.value.failures["db1b"], zipfile.BadZipFile)
    assert session.ran == ["db1b"] * 3
    assert waits == [2, 4]


def test_combined_error_chains_each_source_traceback(tmp_path):
    session = FakeSession({"p12": [ValueError("unexpected columns")]})

    with pytest.raises(IngestError) as raised:
        run_all(raw_folder=tmp_path, session=session)

    cause = raised.value.__cause__
    assert isinstance(cause, ExceptionGroup)
    assert list(cause.exceptions) == list(raised.value.failures.values())
    formatted = "".join(traceback.format_exception(raised.value))
    assert "in _archive" in formatted  # where p12 raised
    assert "in _ingest_custom" in formatted  # where custom raised


def test_other_errors_fail_at_once(tmp_path, waits):
    error = ValueError("unexpected columns")
    session = FakeSession({"p12": [error]})

    with pytest.raises(IngestError) as raised:
        run_all("p12", raw_folder=tmp_path, session=session)

    assert raised.value.failures == {"p12": error}
    assert raised.value.fetched == {}
    assert session.ran == ["p12"]
    assert waits == []


def test_missing_cbd_csv_fails_at_once_and_names_the_path(tmp_path, waits):
    with pytest.raises(IngestError) as raised:
        run_all(raw_folder=tmp_path, session=FakeSession())

    assert list(raised.value.failures) == ["custom"]
    assert isinstance(raised.value.failures["custom"], FileNotFoundError)
    assert str(tmp_path / "custom" / "airport_cbd_distances.csv") in str(raised.value)
    assert list(raised.value.fetched) == ORDER[:-1]
    assert waits == []


def test_corrupt_manifest_fails_only_its_source(tmp_path, waits):
    write_cbd_csv(tmp_path)
    (tmp_path / "p6").mkdir()
    (tmp_path / "p6" / "manifest.json").write_text("not json")

    with pytest.raises(IngestError) as raised:
        run_all(raw_folder=tmp_path, session=FakeSession())

    assert list(raised.value.failures) == ["p6"]
    assert list(raised.value.fetched) == [name for name in ORDER if name != "p6"]
    assert waits == []


def test_retry_keeps_periods_saved_by_failed_attempts(tmp_path, capsys):
    error = requests.ConnectionError("reset")
    session = FakeSession({"p12": [None, None, error, None, error]})

    fetched = run_all("p12", raw_folder=tmp_path, session=session)

    assert fetched == {"p12": YEARS}
    assert terminal_lines(capsys)[-1] == "INFO ingestion/p12  5 downloaded, 0 reused"


def test_rewritten_periods_count_as_downloaded_not_reused(tmp_path, capsys):
    run_all("p12", raw_folder=tmp_path, session=FakeSession())
    for year in ("2021", "2022"):
        (tmp_path / "p12" / f"{year}.parquet").unlink()
    capsys.readouterr()
    session = FakeSession({"p12": [None, requests.ConnectionError("reset")]})

    fetched = run_all("p12", raw_folder=tmp_path, session=session)

    assert fetched == {"p12": ["2021", "2022"]}
    assert terminal_lines(capsys)[-1] == "INFO ingestion/p12  2 downloaded, 3 reused"


def test_each_source_logs_one_line(tmp_path, capsys):
    write_cbd_csv(tmp_path)
    run_all(raw_folder=tmp_path, session=FakeSession())
    first = terminal_lines(capsys)
    run_all(raw_folder=tmp_path, session=FakeSession())
    second = terminal_lines(capsys)

    assert first == [
        f"INFO ingestion/{name}  {len(PERIODS[name])} downloaded, 0 reused" for name in ORDER
    ]
    assert second == [
        *(
            f"INFO ingestion/{name}  0 downloaded, {len(PERIODS[name])} reused"
            for name in ORDER[:-1]
        ),
        "INFO ingestion/custom  1 downloaded, 0 reused",
    ]


def test_log_file_holds_the_counts_and_the_traceback_of_a_failed_source(tmp_path, capsys):
    path = log.configure()
    assert path is not None
    errors = [requests.ConnectionError("reset") for _ in range(3)]
    run_all("p12", raw_folder=tmp_path / "raw", session=FakeSession())
    capsys.readouterr()

    with pytest.raises(IngestError):
        run_all("p6", raw_folder=tmp_path / "raw", session=FakeSession({"p6": list(errors)}))

    records = [json.loads(line) for line in path.read_text().splitlines()]
    counts, failure = records[0], records[-1]
    assert (counts["service"], counts["service_type"]) == ("ingestion", "p12")
    assert (counts["downloaded"], counts["reused"]) == (5, 0)
    assert (failure["service"], failure["service_type"]) == ("ingestion", "p6")
    assert failure["error_type"] == "ConnectionError"
    assert "in _archive" in failure["traceback"]
    # The raised IngestError is what shows the failure on the terminal.
    assert [line.split()[2] for line in terminal_lines(capsys)] == ["attempt", "attempt"]


def test_keyboard_interrupt_stops_the_run(tmp_path):
    session = FakeSession({"p12": [KeyboardInterrupt()]})

    with pytest.raises(KeyboardInterrupt):
        run_all(raw_folder=tmp_path, session=session)

    assert session.ran[-1] == "p12"
    assert not (tmp_path / "p6").exists()
