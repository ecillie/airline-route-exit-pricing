"""Make sure the four inputs of the thesis table are downloaded, each in its own source folder."""

import zipfile
from functools import partial
from pathlib import Path
from typing import NoReturn

import requests

from ...util.paths import raw_dir
from ..common.periods import expand
from ..db1b.download import download_db1b
from ..gdp.download import PERIOD as GDP_PERIOD
from ..gdp.download import download_gdp
from ..jet_fuel.download import PERIOD as JET_FUEL_PERIOD
from ..jet_fuel.download import download_jet_fuel
from ..t100_mark.download import download_t100_mark

DB1B_RANGE = ("2021Q4", "2023Q4")
T100_MARK_RANGE = ("2021", "2023")
# The periods the thesis needs, by the name of the source folder that keeps them.
INPUTS = {
    "db1b": expand("quarter", *DB1B_RANGE),
    "t100_mark": expand("year", *T100_MARK_RANGE),
    "gdp": [GDP_PERIOD],
    "jet_fuel": [JET_FUEL_PERIOD],
}
# Network and bad-response errors, which another attempt may get past.
RETRYABLE = (requests.RequestException, RuntimeError, zipfile.BadZipFile)


def raise_input_failures(failures: dict[str, Exception]) -> NoReturn:
    """Raise one error that names each failed input of ``failures``.

    It is a ``RuntimeError`` when another attempt may help, otherwise a ``ValueError``.
    """
    causes = "; ".join(f"{name} ({type(e).__name__}: {e})" for name, e in failures.items())
    retry = any(isinstance(error, RETRYABLE) for error in failures.values())
    error_type = RuntimeError if retry else ValueError
    raise error_type(causes) from ExceptionGroup("input failures", list(failures.values()))


def download_thesis_construction(
    folder: Path | None = None,
    *,
    session: requests.Session | None = None,
) -> list[str]:
    """Download the missing periods of every input; return them as ``source/period``.

    Nothing is written to ``folder``: each input goes to the folder of its source beside it.
    An input that fails does not stop the others. The error raised afterwards names each failed
    input, and is a ``RuntimeError`` when another attempt may help, otherwise a ``ValueError``.
    """
    target = folder if folder is not None else raw_dir() / "thesis_construction"
    root = target.parent
    downloads = {
        "db1b": partial(download_db1b, start=DB1B_RANGE[0], end=DB1B_RANGE[1]),
        "t100_mark": partial(download_t100_mark, start=T100_MARK_RANGE[0], end=T100_MARK_RANGE[1]),
        "gdp": download_gdp,
        "jet_fuel": download_jet_fuel,
    }
    fetched: list[str] = []
    failures: dict[str, Exception] = {}
    for name, download in downloads.items():
        try:
            periods = download(root / name, session=session)
        except Exception as exc:
            failures[name] = exc
        else:
            fetched.extend(f"{name}/{period}" for period in periods)
    if failures:
        raise_input_failures(failures)
    return fetched
