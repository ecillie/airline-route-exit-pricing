"""Where cleaning reads On-Time from: a given local folder, or a copy of the shared volume."""

import os
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from databricks import sdk

from ... import storage
from ...ingestion.common import volume_sync
from ...ingestion.common.periods import expand
from ...ingestion.on_time.download import FIRST_MONTH
from ...util.paths import VOLUME_ROOT

# The month the volume must reach: one that ends earlier is a backfill that has not finished.
REQUIRED_THROUGH = "2025-12"


class VolumeAccessError(RuntimeError):
    """The Databricks volume could not be read, so On-Time was not fetched."""


def _published_with_new_client() -> tuple[storage.Files, list[str]]:
    """A new client's files API and the published months, the read that shows the login works."""
    profile = os.environ.get("DATABRICKS_CONFIG_PROFILE")
    try:
        client = sdk.WorkspaceClient()
        profile = client.config.profile
        published = storage.published_periods(client.files, "on_time")
    except Exception as error:
        login = "databricks auth login" + (f" --profile {profile}" if profile else "")
        raise VolumeAccessError(
            f"Cannot read {VOLUME_ROOT}, so On-Time was not fetched. If the login has expired, "
            f"run `{login}`; to use local files instead, run `clean --local-only` or give a raw "
            f"folder. Databricks said: {error}"
        ) from error
    return client.files, published


def _check_months(published: list[str]) -> None:
    if not published:
        raise ValueError("The volume has no published On-Time months; run ingest first")
    expected = expand("month", FIRST_MONTH, max(published[-1], REQUIRED_THROUGH))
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

    ``ValueError`` is raised when the volume has no published month, lacks one from the first
    month through ``REQUIRED_THROUGH`` (or through its newest, if later), or holds data that
    differs from its recorded checksum. With no ``files`` given, ``VolumeAccessError`` is raised
    when the volume cannot be read.
    """
    if folder is not None:
        yield folder
        return
    if files is None:
        files, published = _published_with_new_client()
    else:
        published = storage.published_periods(files, "on_time")
    _check_months(published)
    with tempfile.TemporaryDirectory(prefix="on_time-") as temporary:
        fetched = Path(temporary)
        volume_sync.restore(files, "on_time", fetched)
        yield fetched
