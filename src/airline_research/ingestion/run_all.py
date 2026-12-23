"""Run every ingestion source in order, or one named source."""

from collections.abc import Callable
from pathlib import Path

import requests

from ..util.paths import raw_dir
from . import airports, b43, custom, db1b, on_time, p6, p10, p12, t100

CBD_CSV_NAME = "airport_cbd_distances.csv"


def _ingest_custom(folder: Path, *, session: requests.Session | None) -> list[str]:
    return [custom.ingest_custom(folder / CBD_CSV_NAME, folder)]


def run_all(
    source: str | None = None,
    *,
    raw_folder: Path | None = None,
    session: requests.Session | None = None,
) -> dict[str, list[str]]:
    """Ingest ``source``, or every source when it is None; return the periods fetched by source.

    Each source writes to ``raw_folder / name``. The custom source reads its CSV from its own
    folder and reconverts it on every run. An unknown ``source`` raises ``ValueError``.
    """
    sources: dict[str, Callable[..., list[str]]] = {
        "on_time": on_time.download_on_time,
        "t100": t100.download_t100,
        "db1b": db1b.download_db1b,
        "p12": p12.download_p12,
        "p6": p6.download_p6,
        "p10": p10.download_p10,
        "b43": b43.download_b43,
        "airports": airports.download_master,
        "custom": _ingest_custom,
    }
    if source is not None and source not in sources:
        raise ValueError(f"Unknown source {source!r}; expected one of {list(sources)}")
    root = raw_dir() if raw_folder is None else raw_folder
    names = sources if source is None else [source]
    return {name: sources[name](root / name, session=session) for name in names}
