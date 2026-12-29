from collections.abc import Iterator

import pytest
from databricks.sdk import WorkspaceClient

from airline_research.util import log


@pytest.fixture(autouse=True)
def isolated_logs(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Keep log files out of the repo and leave no log handler behind."""
    monkeypatch.setenv(log.LOG_DIR_VARIABLE, str(tmp_path_factory.mktemp("logs")))
    yield
    log.reset()


@pytest.fixture(autouse=True)
def blocked_databricks(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that creates a real Databricks client."""

    def refuse(*args: object, **kwargs: object) -> None:
        # pytest.fail is not an Exception, so error handling in the code under test cannot hide it.
        pytest.fail("Tests must not create a real Databricks client; pass a fake one instead.")

    # Patching the class also covers modules that imported the name before this fixture ran.
    monkeypatch.setattr(WorkspaceClient, "__init__", refuse)
