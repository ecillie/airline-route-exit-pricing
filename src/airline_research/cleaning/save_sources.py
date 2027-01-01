"""Save the cleaned tables of one source in the cleaned volume.

A source with a period kind has one table per raw period; any other source has a single table.
"""

import logging
import tempfile
import time
import traceback
from collections.abc import Sequence
from pathlib import Path

from databricks.sdk.errors import NotFound

from .. import storage, table_storage
from ..ingestion.common import volume_sync
from ..ingestion.common.manifest import read_manifest
from ..ingestion.common.periods import expand
from ..util.paths import cleaned_table_dir
from .raw_sources import PERIOD_KINDS, _list_published
from .source_tables import SOURCES, clean_period

logger = logging.getLogger(__name__)


class SaveError(RuntimeError):
    """A source was not saved, or only in part.

    ``failures`` holds the error of each raw period that failed, ``missing`` the periods between
    the first and the last published one that are not published, and ``saved`` the periods that
    this save wrote all the same. All three are empty when the source was refused as a whole.
    The message is ``summary`` followed by each failed period and the missing ones.
    """

    def __init__(
        self,
        summary: str,
        *,
        failures: dict[str, Exception] | None = None,
        missing: Sequence[str] = (),
        saved: Sequence[str] = (),
    ) -> None:
        self.failures = failures or {}
        self.missing = list(missing)
        self.saved = list(saved)
        parts = [summary]
        parts += [f"{period} failed: {error}" for period, error in self.failures.items()]
        if self.missing:
            parts.append(f"missing from the raw volume: {', '.join(self.missing)}")
        super().__init__("; ".join(parts))


def save_source(
    source: str,
    *,
    periods: Sequence[str] | None = None,
    force: bool = False,
    files: storage.Files | None = None,
) -> list[str]:
    """Save the cleaned table of each published raw period of ``source``; return those saved.

    A source without a period kind has one raw file and saves it as the source's single table.
    A table already saved is skipped while its raw data is unchanged, unless ``force``.
    ``periods`` names the periods to save, by default every published one. ``files`` is the
    volume's files API, by default that of a new ``WorkspaceClient``.

    Raises:
        VolumeAccessError: The raw volume cannot be read; nothing was saved.
        SaveError: No raw file of the source is published, or more than one of a source without
            a period kind, and nothing was saved. Or a period failed or was asked for but is not
            published, or a source with a period kind lacks a period between its first and last;
            every other period was saved or skipped.
    """
    if source not in SOURCES:
        raise ValueError(f"Unknown source: {source!r}")
    files, listed = _list_published([source], files, stay_local=None)
    published = listed[source]
    if not published:
        raise SaveError(
            f"Nothing of {source} was saved; no raw file of it is published in the raw volume"
        )
    if source not in PERIOD_KINDS and len(published) > 1:
        # All of them would go to the same table, each replacing the one before.
        raise SaveError(
            f"Nothing of {source} was saved; it has a single cleaned table, but "
            f"{len(published)} raw files of it are published in the raw volume: "
            f"{', '.join(published)}"
        )
    missing: list[str] = []
    if source in PERIOD_KINDS:
        every = expand(PERIOD_KINDS[source], published[0], published[-1])
        missing = sorted(set(every) - set(published))
    if force:
        saved_before = set()
    elif source in PERIOD_KINDS:
        saved_before = set(table_storage.saved_periods(files, source))
    else:
        # A single table is not listed among the periods; _is_current finds out if it exists.
        saved_before = set(published)

    saved: list[str] = []
    failures: dict[str, Exception] = {}
    for period in published if periods is None else sorted(set(periods)):
        started = time.monotonic()
        try:
            if period not in published:
                raise ValueError(f"{period} is not published in the raw volume")
            if period in saved_before and _is_current(files, source, period):
                outcome = "Skipped unchanged"
            else:
                _save_period(files, source, period)
                saved.append(period)
                outcome = "Saved"
        except Exception as error:
            # The traceback would otherwise keep the period's table in memory until the end.
            traceback.clear_frames(error.__traceback__)
            failures[period] = error
            logger.error(
                "Failed %s %s after %.1f s: %s", source, period, time.monotonic() - started, error
            )
        else:
            logger.info("%s %s %s in %.1f s", outcome, source, period, time.monotonic() - started)

    if failures or missing:
        raise SaveError(
            f"Saving {source} was incomplete", failures=failures, missing=missing, saved=saved
        )
    return saved


def _is_current(files: storage.Files, source: str, period: str) -> bool:
    try:
        record = table_storage.read_table_record(files, _table_dir(source, period))
    except NotFound:
        return False
    return not table_storage.changed_inputs(files, record)


def _table_dir(source: str, period: str) -> str:
    return cleaned_table_dir(source, period if source in PERIOD_KINDS else None)


def _save_period(files: storage.Files, source: str, period: str) -> None:
    with tempfile.TemporaryDirectory(prefix="raw-") as temporary:
        folder = Path(temporary)
        volume_sync.restore(files, source, folder, periods=[period])
        # The manifest holds the checksum of the data just restored, which the volume's record
        # may no longer do if the period was published again meanwhile.
        raw = read_manifest(folder)[period]
        frame = clean_period(source, period, folder / raw.file)
        table_storage.save_table(
            files,
            frame,
            _table_dir(source, period),
            inputs=[
                table_storage.TableInput(
                    folder=volume_sync._volume_folder(source, period), sha256=raw.sha256
                )
            ],
        )
