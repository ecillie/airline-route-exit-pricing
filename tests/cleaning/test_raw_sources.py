"""The sources of each cleaning topic and the airport report: completeness and fetching."""

from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from databricks.sdk.service.files import DirectoryEntry
from test_volume_storage import FakeFiles, Response

from airline_research import storage
from airline_research.cleaning.on_time import load_ontime
from airline_research.cleaning.raw_sources import (
    REQUIRED_THROUGH,
    TOPIC_SOURCES,
    IncompleteSourceError,
    SourceFetchError,
    VolumeAccessError,
    open_raw_sources,
    periods_to_fetch,
)
from airline_research.ingestion.common.manifest import read_manifest, record_period
from airline_research.util.paths import VOLUME_ROOT, on_time_volume_dir, volume_dir

YEARS = ["2021", "2022", "2023", "2024", "2025"]
MONTHS = [f"{year}-{month:02d}" for year in YEARS for month in range(1, 13)]
DB1B_QUARTERS = [f"{year}Q{q}" for year in YEARS for q in range(1, 5)][:18]  # to 2025Q2
THESIS_QUARTERS = DB1B_QUARTERS[3:12]  # 2021Q4 to 2023Q4
COMPLETE = {
    "t100": YEARS,
    "db1b": DB1B_QUARTERS,
    "on_time": MONTHS,
    "p12": YEARS,
    "p6": YEARS,
    "p10": YEARS,
    "b43": YEARS,
    "custom": ["airport_cbd_distances"],
}


def error_for(topic: str, source: str, published: list[str]) -> str:
    with pytest.raises(IncompleteSourceError) as raised:
        periods_to_fetch(topic, source, published)
    return str(raised.value)


def missing_error(source: str, missing: str, years: str = "") -> str:
    """The error for ``missing`` periods, up to what only some sources add."""
    return (
        f"The volume lacks {source} periods {missing}; "
        f"run `uv run airline-research ingest --only {source}{years}` to publish them"
    )


def unpublished_quarters(year: str) -> str:
    """What the error for DB1B adds when its command asks for the quarters of ``year``."""
    return (
        f". That fails if BTS lacks a quarter of {year}; "
        "`uv run airline-research ingest --only db1b` then publishes the quarters it saved"
    )


def test_each_topic_needs_the_sources_of_the_readme_table():
    assert {topic: set(sources) for topic, sources in TOPIC_SOURCES.items()} == {
        "route_exits": {"t100", "on_time"},
        "ulcc": {"t100", "db1b"},
        "business_model": {"t100", "db1b", "on_time", "p12", "p6", "p10", "b43", "custom"},
        "thesis_construction": {"db1b", "t100_mark", "gdp", "jet_fuel"},
        "airports": {"t100", "db1b", "airports"},
    }


@pytest.mark.parametrize("source", COMPLETE)
def test_a_complete_source_gives_every_published_period_sorted(source):
    published = list(reversed(COMPLETE[source]))

    assert periods_to_fetch("business_model", source, published) == COMPLETE[source]


@pytest.mark.parametrize("source", [source for source in COMPLETE if source != "custom"])
def test_every_missing_period_is_named_with_the_source_and_the_ingest_command(source):
    complete = COMPLETE[source]
    absent = [complete[0], complete[len(complete) // 2], complete[-1]]

    message = error_for("business_model", source, [p for p in complete if p not in absent])

    assert message == missing_error(source, ", ".join(absent))


@pytest.mark.parametrize(
    ("source", "later", "gap", "years", "added"),
    [
        ("t100", "2027", "2026", " --start-year 2026 --end-year 2026", ""),
        (
            "db1b",
            "2025Q4",
            "2025Q3",
            " --start-year 2025 --end-year 2025",
            unpublished_quarters("2025"),
        ),
        ("on_time", "2026-02", "2026-01", "", ""),  # ingest already runs to the newest month
    ],
)
def test_a_gap_before_the_newest_published_period_is_missing(source, later, gap, years, added):
    message = error_for("business_model", source, [*COMPLETE[source], later])

    assert message == missing_error(source, gap, years) + added


@pytest.mark.parametrize(
    ("source", "published", "missing", "added"),
    [
        ("t100", ["2021", "2023", "2024", "2025", "2028"], "2022, 2026, 2027", ""),
        (
            "db1b",
            [q for q in DB1B_QUARTERS if q != "2022Q4"] + ["2027Q2"],
            "2022Q4, 2025Q3, 2025Q4, 2026Q1, 2026Q2, 2026Q3, 2026Q4, 2027Q1",
            unpublished_quarters("2027"),
        ),
    ],
)
def test_the_ingest_years_run_from_the_first_to_the_last_missing_period(
    source, published, missing, added
):
    message = error_for("ulcc", source, published)

    assert message == missing_error(source, missing, " --start-year 2022 --end-year 2027") + added


@pytest.mark.parametrize(
    ("topic", "source"),
    [
        ("no_such_topic", "t100"),
        ("route_exits", "db1b"),
        ("thesis_construction", "t100"),
        ("ulcc", "no_such_source"),
    ],
)
def test_a_topic_that_does_not_read_the_source_is_refused(topic, source):
    with pytest.raises(ValueError, match=f"{topic}.*{source}") as raised:
        periods_to_fetch(topic, source, YEARS)

    assert not isinstance(raised.value, IncompleteSourceError)


def test_periods_outside_the_default_range_are_fetched_too():
    published = ["2019", *YEARS, "2026"]

    assert periods_to_fetch("ulcc", "t100", published) == published


def test_on_time_is_required_through_december_2025():
    assert REQUIRED_THROUGH == "2025-12"


def test_volume_without_2025q1_is_complete_for_the_thesis_but_not_for_ulcc():
    published = [quarter for quarter in DB1B_QUARTERS if quarter != "2025Q1"]

    assert periods_to_fetch("thesis_construction", "db1b", published) == THESIS_QUARTERS
    assert "db1b periods 2025Q1;" in error_for("ulcc", "db1b", published)


@pytest.mark.parametrize(
    ("source", "published", "expected"),
    [
        ("t100_mark", YEARS, ["2021", "2022", "2023"]),
        ("gdp", ["gdp"], ["gdp"]),
        ("jet_fuel", ["jet_fuel"], ["jet_fuel"]),
    ],
)
def test_the_thesis_gets_only_its_own_periods(source, published, expected):
    assert periods_to_fetch("thesis_construction", source, published) == expected


@pytest.mark.parametrize(
    ("source", "published", "missing"),
    [
        ("db1b", THESIS_QUARTERS[1:], "2021Q4"),
        ("t100_mark", ["2021", "2022"], "2023"),
        ("gdp", [], "gdp"),
        ("jet_fuel", [], "jet_fuel"),
    ],
)
def test_the_thesis_fails_when_one_of_its_periods_is_missing(source, published, missing):
    message = error_for("thesis_construction", source, published)

    assert message == missing_error(source, missing)


def test_missing_airport_distances_say_how_to_publish_or_to_make_the_template():
    message = error_for("business_model", "custom", [])

    assert message == missing_error("custom", "airport_cbd_distances") + (
        ". That publishes the hand-made CSV data/raw/custom/airport_cbd_distances.csv; "
        "to make the airport template for it first, run "
        "`uv run airline-research clean --only business_model --local-only`"
    )


class CountingFiles(FakeFiles):
    def __init__(self) -> None:
        super().__init__()
        self.downloads: Counter[str] = Counter()
        self.listings: Counter[str] = Counter()

    def download(self, file_path: str) -> Response:
        self.downloads[file_path] += 1
        return super().download(file_path)

    def list_directory_contents(self, directory_path: str) -> Iterator[DirectoryEntry]:
        self.listings[directory_path] += 1
        return super().list_directory_contents(directory_path)

    def data_downloads(self) -> dict[str, int]:
        return {
            path: count for path, count in self.downloads.items() if path.endswith("data.parquet")
        }


def volume_folder(source: str, period: str) -> str:
    return on_time_volume_dir(period) if source == "on_time" else volume_dir(source, period)


def data_path(source: str, period: str) -> str:
    return f"{volume_folder(source, period)}/data.parquet"


def volume(tmp_path: Path, **sources: list[str]) -> CountingFiles:
    files = CountingFiles()
    for source, periods in sources.items():
        folder = tmp_path / "other_machine" / source
        for period in periods:
            staged = tmp_path / "staged.parquet"
            pq.write_table(pa.table({"Origin": [period]}), staged)
            record = record_period(
                folder,
                period,
                staged,
                rows=1,
                url=f"https://example.test/{source}/{period}.zip",
                downloaded_at="2024-11-02T14:03:05+00:00",
            )
            storage.upload_data_file(
                files, folder / record.file, record, volume_folder(source, period)
            )
    files.downloads.clear()
    files.listings.clear()
    return files


def complete_volume(tmp_path: Path, *sources: str) -> CountingFiles:
    return volume(tmp_path, **{source: COMPLETE[source] for source in sources})


def thesis_volume(tmp_path: Path, **others: list[str]) -> CountingFiles:
    thesis = {
        "db1b": THESIS_QUARTERS,
        "t100_mark": ["2021", "2022", "2023"],
        "gdp": ["gdp"],
        "jet_fuel": ["jet_fuel"],
    }
    return volume(tmp_path, **{**thesis, **others})


def fetched(root: Path) -> set[str]:
    return {path.name for path in root.iterdir()}


def test_shared_sources_are_listed_once_and_each_file_is_downloaded_once(tmp_path: Path) -> None:
    files = complete_volume(tmp_path, "t100", "db1b", "on_time")

    with open_raw_sources(["route_exits", "ulcc"], files=files) as sources:
        assert files.data_downloads() == {}
        with sources.topic("route_exits") as root:
            assert fetched(root) == {"t100", "on_time"}
            assert sorted(read_manifest(root / "on_time")) == MONTHS
            month = load_ontime(root / "on_time", "2025-12", columns=["origin"])
            assert month["origin"].tolist() == ["2025-12"]
        with sources.topic("ulcc") as root:
            assert sorted(read_manifest(root / "t100")) == YEARS
            assert sorted(read_manifest(root / "db1b")) == DB1B_QUARTERS

    assert files.data_downloads() == {
        data_path(source, period): 1
        for source in ("t100", "db1b", "on_time")
        for period in COMPLETE[source]
    }
    assert f"{VOLUME_ROOT}/t100" in files.listings
    assert set(files.listings.values()) == {1}


@pytest.mark.parametrize(
    "order", [("thesis_construction", "ulcc"), ("ulcc", "thesis_construction")]
)
def test_a_shared_source_holds_the_periods_of_every_topic(
    tmp_path: Path, order: tuple[str, str]
) -> None:
    files = thesis_volume(tmp_path, t100=YEARS, db1b=DB1B_QUARTERS)

    with open_raw_sources(order, files=files) as sources:
        for topic in order:
            with sources.topic(topic) as root:
                assert sorted(read_manifest(root / "db1b")) == DB1B_QUARTERS

    assert files.downloads[data_path("db1b", THESIS_QUARTERS[0])] == 1


def test_an_incomplete_topic_adds_no_periods_to_a_shared_source(tmp_path: Path) -> None:
    files = thesis_volume(tmp_path, db1b=DB1B_QUARTERS)

    with open_raw_sources(["business_model", "thesis_construction"], files=files) as sources:
        with pytest.raises(IncompleteSourceError):
            with sources.topic("business_model"):
                pytest.fail("the block must not run")
        assert files.data_downloads() == {}
        with sources.topic("thesis_construction") as root:
            assert sorted(read_manifest(root / "db1b")) == THESIS_QUARTERS


def test_a_source_is_deleted_after_the_last_topic_that_needs_it(tmp_path: Path) -> None:
    files = complete_volume(tmp_path, "t100", "db1b", "on_time")

    with open_raw_sources(["route_exits", "ulcc"], files=files) as sources:
        with sources.topic("route_exits") as root:
            pass
        assert fetched(root) == {"t100"}
        with sources.topic("ulcc"):
            pass
        assert fetched(root) == set()

    assert not root.exists()


@pytest.mark.parametrize("fails", [False, True], ids=["succeeds", "raises"])
def test_the_temporary_folder_is_gone_after_the_run(tmp_path: Path, fails: bool) -> None:
    files = complete_volume(tmp_path, "t100", "db1b")
    seen: list[Path] = []

    def use() -> None:
        with open_raw_sources(["ulcc"], files=files) as sources:
            with sources.topic("ulcc") as root:
                seen.append(root)
                if fails:
                    raise RuntimeError("boom")

    if fails:
        with pytest.raises(RuntimeError, match="boom"):
            use()
    else:
        use()

    assert not seen[0].exists()


@pytest.mark.parametrize(
    ("source", "period", "folder", "later"),
    [
        ("t100", "2022", "t100/period=2022", ["ulcc"]),
        ("on_time", "2021-02", "on_time/year=2021/month=02", []),
    ],
)
def test_a_wrong_checksum_fails_only_the_topics_that_need_the_source(
    tmp_path: Path, source: str, period: str, folder: str, later: list[str]
) -> None:
    files = thesis_volume(tmp_path, t100=YEARS, db1b=DB1B_QUARTERS, on_time=MONTHS)
    files.stored[data_path(source, period)] = b"damaged"
    topics = ["route_exits", "thesis_construction", *later]
    errors = []

    with open_raw_sources(topics, files=files) as sources:
        with pytest.raises(SourceFetchError) as raised:
            with sources.topic("route_exits"):
                pytest.fail("the block must not run")
        errors.append(raised.value)
        with sources.topic("thesis_construction") as root:
            assert fetched(root) == {"db1b", "t100_mark", "gdp", "jet_fuel"}
        for topic in later:
            with pytest.raises(SourceFetchError) as raised:
                with sources.topic(topic):
                    pytest.fail("the block must not run")
            errors.append(raised.value)

    for error in errors:
        assert f"Cannot fetch {source} " in str(error)
        assert folder in str(error)
        assert isinstance(error.__cause__, storage.ChecksumError)
    assert files.downloads[data_path(source, period)] == 1


@pytest.mark.parametrize("fails_at", ["sign-in", "read"])
@pytest.mark.parametrize("profile", ["work", None])
def test_a_login_failure_says_how_to_log_in_or_stay_local(
    fails_at: str, profile: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = MagicMock()
    client.config.profile = profile
    client.files.list_directory_contents.side_effect = PermissionError("token expired")

    def connect() -> MagicMock:
        if fails_at == "sign-in":
            raise ValueError("token expired")
        return client

    monkeypatch.setattr("databricks.sdk.WorkspaceClient", connect)
    # A client that cannot sign in has no profile of its own to name.
    if profile:
        monkeypatch.setenv("DATABRICKS_CONFIG_PROFILE", profile)
    else:
        monkeypatch.delenv("DATABRICKS_CONFIG_PROFILE", raising=False)

    with pytest.raises(VolumeAccessError) as raised:
        with open_raw_sources(["ulcc"]):
            pytest.fail("the block must not run")

    suffix = f" --profile {profile}" if profile else ""
    assert str(raised.value) == (
        f"Cannot read {VOLUME_ROOT}, so no raw data was fetched. "
        f"If the login has expired, run `databricks auth login{suffix}`; "
        "to use local files instead, run `clean --local-only` or give a raw folder. "
        "Databricks said: token expired"
    )


def test_a_listing_that_fails_late_downloads_nothing(tmp_path: Path) -> None:
    class RefusesDb1b(CountingFiles):
        def list_directory_contents(self, directory_path: str) -> Iterator[DirectoryEntry]:
            if directory_path.endswith("/db1b"):
                raise PermissionError("denied")
            return super().list_directory_contents(directory_path)

    files = RefusesDb1b()
    files.stored = complete_volume(tmp_path, "t100").stored

    with pytest.raises(VolumeAccessError, match="denied"):
        with open_raw_sources(["ulcc"], files=files):
            pytest.fail("the block must not run")

    assert files.data_downloads() == {}


def test_the_client_files_are_used_when_none_are_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = MagicMock(files=complete_volume(tmp_path, "t100", "db1b"))
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", lambda: client)

    with open_raw_sources(["ulcc"]) as sources:
        with sources.topic("ulcc") as root:
            assert sorted(read_manifest(root / "t100")) == YEARS


@pytest.mark.parametrize(
    ("months", "missing"),
    [
        ([], "2021-01, 2021-02"),
        (MONTHS[1:], "2021-01;"),
        ([*MONTHS[:1], *MONTHS[3:]], "2021-02, 2021-03;"),
        (["2020-12"], "2021-01, 2021-02"),
        (MONTHS[:-2], "2025-11, 2025-12;"),
    ],
    ids=["none", "no first month", "gap", "only before the first month", "ends early"],
)
def test_an_incomplete_volume_fails_the_topic_before_it_fetches(
    tmp_path: Path, months: list[str], missing: str
) -> None:
    files = volume(tmp_path, t100=YEARS, on_time=months)

    with open_raw_sources(["route_exits"], files=files) as sources:
        with pytest.raises(IncompleteSourceError, match=f"on_time periods {missing}"):
            with sources.topic("route_exits"):
                pytest.fail("the block must not run")

    assert files.data_downloads() == {}


def test_months_after_2025_12_are_fetched_too(tmp_path: Path) -> None:
    months = [*MONTHS, "2026-01", "2026-02"]
    files = volume(tmp_path, t100=YEARS, on_time=months)

    with open_raw_sources(["route_exits"], files=files) as sources:
        with sources.topic("route_exits") as root:
            assert sorted(read_manifest(root / "on_time")) == months


def airport_volume(tmp_path: Path, **others: list[str]) -> CountingFiles:
    sources = {"t100": YEARS, "db1b": DB1B_QUARTERS, "airports": ["master"]}
    return volume(tmp_path, **{**sources, **others})


def test_the_airport_report_gets_its_three_sources_in_a_temporary_folder(tmp_path: Path) -> None:
    years, quarters = ["2019", *YEARS], [*DB1B_QUARTERS, "2025Q3"]
    files = airport_volume(tmp_path, t100=years, db1b=quarters)

    with open_raw_sources(["airports"], files=files) as sources:
        with sources.topic("airports") as root:
            assert fetched(root) == {"t100", "db1b", "airports"}
            assert sorted(read_manifest(root / "t100")) == years
            assert sorted(read_manifest(root / "db1b")) == quarters
            assert sorted(read_manifest(root / "airports")) == ["master"]

    assert not root.exists()


@pytest.mark.parametrize(
    ("source", "published", "message"),
    [
        ("airports", [], missing_error("airports", "master")),
        ("t100", YEARS[1:], missing_error("t100", "2021")),
        ("db1b", DB1B_QUARTERS[:-1], missing_error("db1b", "2025Q2")),
    ],
    ids=["no master table", "no T-100 year", "no DB1B quarter"],
)
def test_an_incomplete_volume_fails_the_airport_report_before_it_fetches(
    tmp_path: Path, source: str, published: list[str], message: str
) -> None:
    files = airport_volume(tmp_path, **{source: published})

    with open_raw_sources(["airports"], files=files) as sources:
        with pytest.raises(IncompleteSourceError) as raised:
            with sources.topic("airports"):
                pytest.fail("the block must not run")

    assert str(raised.value) == message
    assert files.data_downloads() == {}


def test_a_login_failure_of_the_airport_report_offers_no_local_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = MagicMock()
    client.config.profile = "work"
    client.files.list_directory_contents.side_effect = PermissionError("token expired")
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", lambda: client)

    with pytest.raises(VolumeAccessError) as raised:
        with open_raw_sources(["airports"]):
            pytest.fail("the block must not run")

    assert str(raised.value) == (
        f"Cannot read {VOLUME_ROOT}, so no raw data was fetched. "
        "If the login has expired, run `databricks auth login --profile work`. "
        "Databricks said: token expired"
    )
