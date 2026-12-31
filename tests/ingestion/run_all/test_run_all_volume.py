import shutil

import pytest
import requests
from test_run_all import ORDER, PERIODS, FakeSession, write_cbd_csv
from test_volume_storage import FakeFiles, UnlistableFiles

from airline_research import storage
from airline_research.ingestion.gdp.download import DEFAULT_AS_OF
from airline_research.ingestion.run_all import IngestError, run_all
from airline_research.ingestion.thesis_construction.download import INPUTS
from airline_research.util.paths import volume_dir


@pytest.fixture(autouse=True)
def no_waits(monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.run_all.time.sleep", lambda seconds: None)
    monkeypatch.setattr(
        "airline_research.ingestion.on_time.download._this_month", lambda: "2026-02"
    )


def published_record(files, source, period):
    return storage.read_record(files, volume_dir(source, period))


def edit_record(files, source, period, *, old, new):
    """Change ``old`` to ``new`` in a published record, so that a replacement shows."""
    path = f"{volume_dir(source, period)}/record.json"
    files.stored[path] = files.stored[path].replace(old.encode(), new.encode())


def spoil_checksum(files, source, period):
    sha = published_record(files, source, period).sha256
    edit_record(files, source, period, old=sha, new="0" * 64)


def files_under(folder):
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file())


def test_every_source_is_published_and_only_the_custom_csv_stays_on_disk(tmp_path):
    files = FakeFiles()
    write_cbd_csv(tmp_path)

    fetched = run_all(raw_folder=tmp_path, session=FakeSession(), volume=files)

    assert fetched == PERIODS
    for name in ORDER:
        assert storage.published_periods(files, name) == PERIODS[name]
    assert files_under(tmp_path) == ["custom/airport_cbd_distances.csv"]


def test_a_second_run_requests_nothing_the_volume_has(tmp_path):
    files = FakeFiles()
    write_cbd_csv(tmp_path)
    run_all(raw_folder=tmp_path, session=FakeSession(), volume=files)
    shutil.rmtree(tmp_path)
    write_cbd_csv(tmp_path)
    session = FakeSession()

    fetched = run_all(raw_folder=tmp_path, session=session, volume=files)

    assert session.ran == []
    assert fetched == {name: [] for name in ORDER}
    assert files_under(tmp_path) == ["custom/airport_cbd_distances.csv"]


def test_the_years_given_limit_what_is_published(tmp_path):
    files = FakeFiles()

    fetched = run_all(
        "p12",
        raw_folder=tmp_path,
        session=FakeSession(),
        start_year=2022,
        end_year=2023,
        volume=files,
    )

    assert fetched == {"p12": ["2022", "2023"]}
    assert storage.published_periods(files, "p12") == ["2022", "2023"]


@pytest.mark.parametrize("source", ["p12", "gdp", "jet_fuel", "airports"])
def test_a_forced_run_replaces_the_volume_copy(tmp_path, source):
    files = FakeFiles()
    run_all(source, raw_folder=tmp_path, session=FakeSession(), volume=files)
    for period in PERIODS[source]:
        spoil_checksum(files, source, period)
    session = FakeSession()

    fetched = run_all(source, raw_folder=tmp_path, session=session, force=True, volume=files)

    assert fetched == {source: PERIODS[source]}
    assert session.ran == [source] * len(PERIODS[source])
    for period in PERIODS[source]:
        assert published_record(files, source, period).sha256 != "0" * 64
    assert files_under(tmp_path) == []


def test_a_forced_run_that_fails_keeps_the_copies_it_did_not_replace(tmp_path):
    files = FakeFiles()
    run_all("p12", raw_folder=tmp_path, session=FakeSession(), volume=files)
    for year in PERIODS["p12"]:
        spoil_checksum(files, "p12", year)
    session = FakeSession({"p12": [None, ValueError("unexpected columns")]})

    with pytest.raises(IngestError, match="unexpected columns"):
        run_all("p12", raw_folder=tmp_path, session=session, force=True, volume=files)

    assert published_record(files, "p12", "2021").sha256 != "0" * 64
    for year in PERIODS["p12"][1:]:
        assert published_record(files, "p12", year).sha256 == "0" * 64
    assert files_under(tmp_path) == []


def test_a_new_run_carries_on_from_the_period_that_failed(tmp_path):
    files = FakeFiles()
    session = FakeSession({"p12": [None, None, ValueError("unexpected columns")]})

    with pytest.raises(IngestError):
        run_all("p12", raw_folder=tmp_path, session=session, volume=files)

    assert storage.published_periods(files, "p12") == ["2021", "2022"]
    assert files_under(tmp_path) == []

    session = FakeSession()
    fetched = run_all("p12", raw_folder=tmp_path, session=session, volume=files)

    assert fetched == {"p12": ["2023", "2024", "2025"]}
    assert session.ran == ["p12"] * 3


@pytest.mark.parametrize("force", [False, True])
def test_a_retry_requests_no_finished_period_again(tmp_path, force):
    files = FakeFiles()
    if force:
        run_all("p12", raw_folder=tmp_path, session=FakeSession(), volume=files)
    session = FakeSession({"p12": [None, requests.ConnectionError("reset")]})

    fetched = run_all("p12", raw_folder=tmp_path, session=session, force=force, volume=files)

    assert fetched == {"p12": PERIODS["p12"]}
    # One request for each year, and one more for the year that failed.
    assert session.ran == ["p12"] * (len(PERIODS["p12"]) + 1)
    assert files_under(tmp_path) == []


def test_gdp_published_for_another_as_of_date_is_replaced(tmp_path):
    files = FakeFiles()
    run_all("gdp", raw_folder=tmp_path, session=FakeSession(), volume=files)
    url = published_record(files, "gdp", "gdp").url
    edit_record(files, "gdp", "gdp", old=DEFAULT_AS_OF, new="2024-01-01")
    session = FakeSession()

    fetched = run_all("gdp", raw_folder=tmp_path, session=session, volume=files)

    assert fetched == {"gdp": ["gdp"]}
    assert session.ran == ["gdp"]
    assert published_record(files, "gdp", "gdp").url == url
    assert files_under(tmp_path) == []


def run_thesis(folder, files, session):
    return run_all("thesis_construction", raw_folder=folder, session=session, volume=files)


def thesis_periods(inputs=INPUTS):
    """The periods of ``inputs`` as a thesis run returns them."""
    return sorted(f"{name}/{period}" for name, periods in inputs.items() for period in periods)


def test_a_thesis_run_publishes_only_the_periods_the_volume_lacks(tmp_path):
    files = FakeFiles()
    run_all("t100_mark", raw_folder=tmp_path, session=FakeSession(), end_year=2021, volume=files)
    session = FakeSession()

    fetched = run_thesis(tmp_path, files, session)

    lacking = INPUTS | {"t100_mark": ["2022", "2023"]}
    assert fetched == {"thesis_construction": thesis_periods(lacking)}
    for name, periods in INPUTS.items():
        assert storage.published_periods(files, name) == periods
    assert session.ran.count("t100_mark") == 2
    assert storage.published_periods(files, "thesis_construction") == []
    assert files_under(tmp_path) == []


def test_a_thesis_run_with_every_input_published_contacts_no_source(tmp_path, caplog):
    files = FakeFiles()
    # Every period of each source, so the volume holds more than the thesis needs.
    for name in INPUTS:
        run_all(name, raw_folder=tmp_path, session=FakeSession(), volume=files)
    session = FakeSession()
    caplog.clear()
    caplog.set_level("INFO")

    fetched = run_thesis(tmp_path, files, session)

    assert fetched == {"thesis_construction": []}
    assert session.ran == []
    assert files_under(tmp_path) == []
    needed = len(thesis_periods())
    counts = [(r.downloaded, r.reused) for r in caplog.records if hasattr(r, "downloaded")]
    assert counts == [(0, needed)]


def test_a_failed_thesis_input_is_named_and_the_others_are_published(tmp_path):
    files = FakeFiles()
    session = FakeSession({"db1b": [ValueError("unexpected columns")]})

    with pytest.raises(IngestError, match=r"db1b \(ValueError: unexpected columns\)"):
        run_thesis(tmp_path, files, session)

    assert storage.published_periods(files, "db1b") == []
    for name in ["t100_mark", "gdp", "jet_fuel"]:
        assert storage.published_periods(files, name) == INPUTS[name]
    assert files_under(tmp_path) == []


def test_a_thesis_retry_requests_no_finished_period_again(tmp_path):
    files = FakeFiles()
    session = FakeSession({"t100_mark": [None, requests.ConnectionError("reset")]})

    fetched = run_thesis(tmp_path, files, session)

    assert fetched == {"thesis_construction": thesis_periods()}
    # One request for each year, and one more for the year that failed.
    assert session.ran.count("t100_mark") == len(INPUTS["t100_mark"]) + 1


def test_a_thesis_input_that_keeps_failing_gets_three_attempts(tmp_path):
    session = FakeSession({"t100_mark": [requests.ConnectionError("reset")] * 9})

    with pytest.raises(IngestError, match=r"t100_mark \(ConnectionError: reset\)"):
        run_thesis(tmp_path, FakeFiles(), session)

    assert session.ran.count("t100_mark") == 3


def test_a_volume_error_fails_only_its_source(tmp_path):
    files = UnlistableFiles(requests.HTTPError("403 refused"), source="p12")
    write_cbd_csv(tmp_path)

    with pytest.raises(IngestError) as raised:
        run_all(raw_folder=tmp_path, session=FakeSession(), volume=files)

    assert list(raised.value.failures) == ["p12"]
    assert list(raised.value.fetched) == [name for name in ORDER if name != "p12"]
