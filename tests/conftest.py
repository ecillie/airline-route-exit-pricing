from collections.abc import Iterator

import pytest

from airline_research.util import log


@pytest.fixture(autouse=True)
def isolated_logs(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Keep log files out of the repo and leave no log handler behind."""
    monkeypatch.setenv(log.LOG_DIR_VARIABLE, str(tmp_path_factory.mktemp("logs")))
    yield
    log.reset()
