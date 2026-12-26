from collections.abc import Iterator
from pathlib import Path

import pytest

from airline_research.util import log


@pytest.fixture(autouse=True)
def isolated_logs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep log files out of the repo and leave no log handler behind."""
    monkeypatch.setenv(log.LOG_DIR_VARIABLE, str(tmp_path))
    yield
    log.reset()
