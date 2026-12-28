import shutil

import pytest
import requests
from test_run_all import ORDER, PERIODS, FakeSession, write_cbd_csv
from test_volume_storage import FakeFiles

from airline_research import storage
from airline_research.ingestion.common.manifest import read_manifest
from airline_research.ingestion.run_all import IngestError, run_all
from airline_research.ingestion.thesis_construction.download import INPUTS
from airline_research.util.paths import VOLUME_ROOT, volume_dir


@pytest.fixture(autouse=True)
def no_waits(monkeypatch):
    monkeypatch.setattr("airline_research.ingestion.run_all.time.sleep", lambda seconds: None)
    monkeypatch.setattr(
        "airline_research.ingestion.on_time.download._this_month", lambda: "2026-02"
    )


def published_sha(files, source, period):
    return storage.read_record(files, volume_dir(source, period)).sha256


def local_sha(root, source, period):
    return read_manifest(root / source)[period].sha256


def test_an_emptied_raw_folder_is_restored_without_contacting_sources(tmp_path):
    files = FakeFiles()
    root = tmp_path / "raw"
    write_cbd_csv(root)
    run_all(raw_folder=root, session=FakeSession(), volume=files)
    shutil.rmtree(root)
    write_cbd_csv(root)
    session = FakeSession()

    fetched = run_all(raw_folder=root, session=session, volume=files)

    assert set(session.ran) == {"on_time"}
    assert fetched == {
        **{name: [] for name in ORDER},
        "on_time": PERIODS["on_time"],
        "custom": PERIODS["custom"],
    }
    for name in ORDER:
        assert sorted(read_manifest(root / name)) == PERIODS[name]


def test_every_source_but_on_time_is_published(tmp_path):
    files = FakeFiles()
    write_cbd_csv(tmp_path)

    run_all(raw_folder=tmp_path, session=FakeSession(), volume=files)

    assert not [path for path in files.stored if path.startswith(f"{VOLUME_ROOT}/on_time")]
    for name in ORDER[1:]:
        assert storage.published_periods(files, name) == PERIODS[name]


@pytest.mark.parametrize(
    ("source", "period"), [("p12", "2022"), ("gdp", "gdp"), ("airports", "master")]
)
def test_a_forced_run_replaces_the_volume_copy(tmp_path, source, period):
    files = FakeFiles()
    run_all(source, raw_folder=tmp_path, session=FakeSession(), volume=files)
    path = f"{volume_dir(source, period)}/record.json"
    files.stored[path] = files.stored[path].replace(
        local_sha(tmp_path, source, period).encode(), b"0" * 64
    )
    session = FakeSession()

    fetched = run_all(source, raw_folder=tmp_path, session=session, force=True, volume=files)

    assert fetched == {source: PERIODS[source]}
    assert session.ran
    assert published_sha(files, source, period) == local_sha(tmp_path, source, period)


def test_a_forced_run_that_fails_publishes_only_what_it_downloaded_again(tmp_path):
    files = FakeFiles()
    run_all("p12", raw_folder=tmp_path, session=FakeSession(), volume=files)
    for year in ("2021", "2023"):
        path = f"{volume_dir('p12', year)}/record.json"
        files.stored[path] = files.stored[path].replace(
            local_sha(tmp_path, "p12", year).encode(), b"0" * 64
        )
    session = FakeSession({"p12": [None, ValueError("unexpected columns")]})

    with pytest.raises(IngestError) as raised:
        run_all("p12", raw_folder=tmp_path, session=session, force=True, volume=files)

    assert "unexpected columns" in str(raised.value)
    assert published_sha(files, "p12", "2021") == local_sha(tmp_path, "p12", "2021")
    # 2023 was not reached, so its old local file must not replace the volume copy.
    assert published_sha(files, "p12", "2023") == "0" * 64


def test_a_thesis_run_publishes_and_restores_its_inputs(tmp_path):
    files = FakeFiles()
    run_all("thesis_construction", raw_folder=tmp_path, session=FakeSession(), volume=files)

    for name, periods in INPUTS.items():
        assert set(periods) <= set(storage.published_periods(files, name))
    assert storage.published_periods(files, "thesis_construction") == []

    shutil.rmtree(tmp_path)
    session = FakeSession()
    fetched = run_all("thesis_construction", raw_folder=tmp_path, session=session, volume=files)

    assert fetched == {"thesis_construction": []}
    assert session.ran == []


def test_a_volume_error_fails_only_its_source(tmp_path):
    class RefusingFiles(FakeFiles):
        def list_directory_contents(self, directory_path):
            if directory_path.endswith("/p12"):
                raise requests.HTTPError("403 refused")
            return super().list_directory_contents(directory_path)

    write_cbd_csv(tmp_path)

    with pytest.raises(IngestError) as raised:
        run_all(raw_folder=tmp_path, session=FakeSession(), volume=RefusingFiles())

    assert list(raised.value.failures) == ["p12"]
    assert list(raised.value.fetched) == [name for name in ORDER if name != "p12"]
