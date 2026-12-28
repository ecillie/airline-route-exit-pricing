"""Where cleaning reads On-Time from: a given local folder, or a copy of the shared volume."""

import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from databricks import sdk

from ... import storage
from ...ingestion.common import volume_sync
from ...ingestion.common.periods import expand
from ...ingestion.on_time.download import FIRST_MONTH


def _check_months(published: list[str]) -> None:
    if not published:
        raise ValueError("The volume has no published On-Time months; run ingest first")
    expected = expand("month", FIRST_MONTH, max(published[-1], FIRST_MONTH))
    if absent := sorted(set(expected) - set(published)):
        raise ValueError(
            f"The volume lacks On-Time months {', '.join(absent)}; run ingest to publish them"
        )


@contextmanager
def on_time_folder(
    folder: Path | None = None, *, files: storage.Files | None = None
) -> Generator[Path]:
    """Yield a folder of On-Time month files and their manifest.

    A given ``folder`` is yielded as it is. Otherwise every published month is fetched from the
    volume into a temporary folder that is removed when the block ends; ``files`` is the volume's
    files API, by default that of a new ``WorkspaceClient``.

    ``ValueError`` is raised when the volume has no published month, lacks one between the first
    month and the newest, or holds data that differs from its recorded checksum.
    """
    if folder is not None:
        yield folder
        return
    if files is None:
        files = sdk.WorkspaceClient().files
    _check_months(storage.published_periods(files, "on_time"))
    with tempfile.TemporaryDirectory(prefix="on_time-") as temporary:
        fetched = Path(temporary)
        volume_sync.restore(files, "on_time", fetched)
        yield fetched
