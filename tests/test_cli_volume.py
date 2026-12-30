from collections.abc import Iterator
from types import SimpleNamespace

import pytest

from airline_research.cleaning import run_all as cleaning
from airline_research.cli import main
from airline_research.ingestion import run_all as ingestion
from airline_research.models import run_all as models
from airline_research.robustness import run_all as robustness
from airline_research.util.paths import VOLUME_ROOT, raw_dir
from airline_research.visualizations import run_all as visualizations


class FakeClient:
    """A workspace client; ``listed`` records each folder read, ``broken`` fails the read."""

    def __init__(self) -> None:
        self.config = SimpleNamespace(profile="work")
        self.files = self
        self.listed: list[str] = []
        self.broken: Exception | None = None

    def list_directory_contents(self, directory_path: str) -> Iterator[object]:
        self.listed.append(directory_path)
        if self.broken:
            raise self.broken
        yield from ()


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    client = FakeClient()
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", lambda: client)
    return client


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str | None, object]]:
    """The source and volume of each ingestion run; no stage does any work."""
    runs: list[tuple[str | None, object]] = []
    monkeypatch.setattr(
        ingestion, "run_all", lambda source, **options: runs.append((source, options["volume"]))
    )
    for module in (cleaning, models, robustness, visualizations):
        monkeypatch.setattr(module, "run_all", lambda only=None, **options: None)
    return runs


@pytest.mark.parametrize("only", [[], ["--only", "p12"]], ids=["every-source", "one-source"])
def test_ingest_uses_the_volume(only: list[str], client: FakeClient, runs: list) -> None:
    main(["ingest", *only])

    assert runs == [(only[1] if only else None, client.files)]
    assert client.listed == [VOLUME_ROOT]


# With no fake client here, creating one fails the test.
@pytest.mark.parametrize("only", [[], ["--only", "p12"]], ids=["every-source", "one-source"])
def test_local_only_creates_no_client(only: list[str], runs: list) -> None:
    main(["ingest", *only, "--local-only"])

    assert runs == [(only[1] if only else None, None)]


def test_thesis_downloads_use_the_volume(client: FakeClient, runs: list) -> None:
    main(["thesis"])

    assert runs == [("thesis_construction", client.files)]


def test_thesis_local_only_creates_no_client_and_cleans_locally(
    runs: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    cleaned: list[tuple[str | None, object]] = []
    monkeypatch.setattr(
        cleaning, "run_all", lambda only=None, **options: cleaned.append((only, options))
    )

    main(["thesis", "--local-only"])

    assert runs == [("thesis_construction", None)]
    assert cleaned == [("thesis_construction", {"raw_folder": raw_dir()})]


def unreadable_volume(login: str, reason: str) -> str:
    """What ingest prints, on one line, when the volume cannot be read."""
    return (
        f"VolumeAccessError: Cannot read {VOLUME_ROOT}, so nothing was downloaded. "
        f"If the login has expired, run `{login}`; --local-only skips the volume. "
        f"Databricks said: {reason}"
    )


@pytest.mark.parametrize("command", ["ingest", "thesis"])
def test_an_expired_login_stops_before_any_download(
    command: str, client: FakeClient, runs: list
) -> None:
    client.broken = PermissionError("token\nexpired")

    with pytest.raises(SystemExit) as exit_info:
        main([command])

    assert exit_info.value.code == unreadable_volume(
        "databricks auth login --profile work", "token expired"
    )
    assert runs == []


@pytest.mark.parametrize("profile", ["team", None])
def test_a_client_that_cannot_sign_in_names_the_known_profile(
    profile: str | None, monkeypatch: pytest.MonkeyPatch, runs: list
) -> None:
    def refuse() -> None:
        raise ValueError("default auth: no credentials")

    monkeypatch.setattr("databricks.sdk.WorkspaceClient", refuse)
    if profile:
        monkeypatch.setenv("DATABRICKS_CONFIG_PROFILE", profile)
    else:
        monkeypatch.delenv("DATABRICKS_CONFIG_PROFILE", raising=False)

    with pytest.raises(SystemExit) as exit_info:
        main(["ingest"])

    suffix = f" --profile {profile}" if profile else ""
    assert exit_info.value.code == unreadable_volume(
        f"databricks auth login{suffix}", "default auth: no credentials"
    )
    assert runs == []
