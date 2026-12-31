"""Publish On-Time months to the shared volume one at a time, keeping none on disk."""

from functools import partial

import requests

from ... import storage
from ..common.volume_sync import publish_period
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
        download = partial(download_months, months=[period], http=http)
        publish_period(volume, "on_time", period, download, overwrite=force)
        uploaded.append(period)
    return sorted(set(published) - set(uploaded))
