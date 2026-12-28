from collections import Counter
from pathlib import Path
from unittest.mock import MagicMock

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_volume_storage import FakeFiles, Response

from airline_research import storage
from airline_research.cleaning.on_time import load_ontime, on_time_folder, source
from airline_research.cleaning.on_time.source import VolumeAccessError
from airline_research.ingestion.common.manifest import read_manifest, record_period
from airline_research.ingestion.common.periods import expand
from airline_research.util.paths import on_time_volume_dir


class CountingFiles(FakeFiles):
    def __init__(self) -> None:
        super().__init__()
        self.downloads: Counter[str] = Counter()

    def download(self, file_path: str) -> Response:
        self.downloads[file_path] += 1
        return super().download(file_path)


def volume(tmp_path: Path, *periods: str) -> CountingFiles:
    files = CountingFiles()
    source = tmp_path / "other_machine"
    for period in periods:
        staged = tmp_path / "staged.parquet"
        pq.write_table(pa.table({"Origin": [period]}), staged)
        record = record_period(
            source,
            period,
            staged,
            rows=1,
            url=f"https://example.test/{period}.zip",
            downloaded_at="2024-11-02T14:03:05+00:00",
        )
        storage.upload_data_file(files, source / record.file, record, on_time_volume_dir(period))
    files.downloads.clear()
    return files


@pytest.fixture
def short_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let a volume of a few months pass as finished."""
    monkeypatch.setattr(source, "REQUIRED_THROUGH", "2021-01")


@pytest.mark.usefixtures("short_floor")
def test_every_published_month_is_fetched_once_and_readable(tmp_path: Path) -> None:
    periods = ["2021-01", "2021-02", "2021-03"]
    files = volume(tmp_path, *periods)

    with on_time_folder(files=files) as folder:
        assert sorted(read_manifest(folder)) == periods
        for period in periods:
            assert load_ontime(folder, period, columns=["origin"])["origin"].tolist() == [period]

    for period in periods:
        assert files.downloads[f"{on_time_volume_dir(period)}/data.parquet"] == 1


@pytest.mark.usefixtures("short_floor")
def test_the_client_files_are_used_when_none_are_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = MagicMock(files=volume(tmp_path, "2021-01"))
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", lambda: client)

    with on_time_folder() as folder:
        assert list(read_manifest(folder)) == ["2021-01"]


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
        with on_time_folder():
            pytest.fail("the block must not run")

    message = str(raised.value)
    suffix = f" --profile {profile}" if profile else ""
    assert f"`databricks auth login{suffix}`" in message
    assert "`clean --local-only`" in message
    assert "token expired" in message


def test_a_given_folder_is_yielded_untouched_without_a_client(tmp_path: Path) -> None:
    # The autouse guard in conftest fails the test if a WorkspaceClient is created.
    given = tmp_path / "local"

    with on_time_folder(given) as folder:
        assert folder == given

    assert not given.exists()


@pytest.mark.usefixtures("short_floor")
@pytest.mark.parametrize("fails", [False, True], ids=["succeeds", "raises"])
def test_the_temporary_folder_is_gone_after_the_block(tmp_path: Path, fails: bool) -> None:
    files = volume(tmp_path, "2021-01")
    seen: list[Path] = []

    def use() -> None:
        with on_time_folder(files=files) as folder:
            seen.append(folder)
            assert folder.is_dir()
            if fails:
                raise RuntimeError("boom")

    if fails:
        with pytest.raises(RuntimeError, match="boom"):
            use()
    else:
        use()

    assert not seen[0].exists()


@pytest.mark.usefixtures("short_floor")
def test_a_wrong_checksum_raises(tmp_path: Path) -> None:
    files = volume(tmp_path, "2021-01")
    files.stored[f"{on_time_volume_dir('2021-01')}/data.parquet"] = b"damaged"

    with pytest.raises(storage.ChecksumError, match="year=2021/month=01"):
        with on_time_folder(files=files):
            pytest.fail("the block must not run")


@pytest.mark.usefixtures("short_floor")
@pytest.mark.parametrize(
    ("periods", "message"),
    [
        ((), "no published On-Time months"),
        (("2021-02", "2021-03"), "lacks On-Time months 2021-01;"),
        (("2021-01", "2021-04"), "lacks On-Time months 2021-02, 2021-03;"),
        (("2020-12",), "lacks On-Time months 2021-01;"),
    ],
    ids=["none", "no first month", "gap", "only before the first month"],
)
def test_an_incomplete_volume_raises_before_fetching(
    tmp_path: Path, periods: tuple[str, ...], message: str
) -> None:
    files = volume(tmp_path, *periods)

    with pytest.raises(ValueError, match=message):
        with on_time_folder(files=files):
            pytest.fail("the block must not run")

    assert not [path for path in files.downloads if path.endswith("data.parquet")]


def test_a_volume_that_ends_before_2025_12_is_refused(tmp_path: Path) -> None:
    files = volume(tmp_path, *expand("month", "2021-01", "2025-10"))

    with pytest.raises(ValueError, match="lacks On-Time months 2025-11, 2025-12;"):
        with on_time_folder(files=files):
            pytest.fail("the block must not run")

    assert not [path for path in files.downloads if path.endswith("data.parquet")]


@pytest.mark.parametrize("newest", ["2025-12", "2026-02"])
def test_a_volume_that_reaches_2025_12_is_read_through_its_newest_month(
    tmp_path: Path, newest: str
) -> None:
    periods = expand("month", "2021-01", newest)

    with on_time_folder(files=volume(tmp_path, *periods)) as folder:
        assert sorted(read_manifest(folder)) == periods
