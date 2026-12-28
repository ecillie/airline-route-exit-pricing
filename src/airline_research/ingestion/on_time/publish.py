"""Publish On-Time months to the shared volume one at a time, keeping none on disk."""

import tempfile
from pathlib import Path

import requests

from ... import storage
from ...util.paths import on_time_volume_dir
from ..common.manifest import read_manifest
from .download import download_months, published_months, wanted_months


def publish_on_time(
    volume: storage.Files,
    uploaded: list[str],
    *,
    start: str | None = None,
    end: str | None = None,
    session: requests.Session | None = None,
    force: bool = False,
) -> list[str]:
    """Upload each wanted month that BTS has and the volume lacks; return the months reused.

    With ``force`` a published month is downloaded again and replaced. Each month is added to
    ``uploaded`` once it is published, and a month already listed there is left alone, so a
    repeated call carries on from the month that failed.
    """
    published = storage.published_periods(volume, "on_time")
    skip = set(uploaded) if force else {*uploaded, *published}
    missing = [period for period in wanted_months(start, end) if period not in skip]
    http = session or requests.Session()
    for period in published_months(http, missing, max(published, default="")):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            download_months(folder, [period], http)
            record = read_manifest(folder)[period]
            storage.upload_data_file(
                volume,
                folder / record.file,
                record,
                on_time_volume_dir(period),
                overwrite=force,
            )
        uploaded.append(period)
    return sorted(set(published) - set(uploaded))
