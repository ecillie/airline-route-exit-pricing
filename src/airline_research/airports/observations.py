"""Collect observed airport identity evidence from input sources."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..gathering.summaries import prepared
from .master_download import normalize_column_name
from .source_service import read_airport_input_chunks


@dataclass(slots=True, kw_only=True, frozen=True)
class EndpointFields:
    code: tuple[str, ...]
    airport_id: tuple[str, ...]
    airport_seq_id: tuple[str, ...]
    city_market_id: tuple[str, ...]
    city_name: tuple[str, ...]
    state_code: tuple[str, ...]
    country_code: tuple[str, ...]


ENDPOINTS = (
    EndpointFields(
        code=("ORIGIN", "ORIGIN_AIRPORT"),
        airport_id=("ORIGIN_AIRPORT_ID",),
        airport_seq_id=("ORIGIN_AIRPORT_SEQ_ID",),
        city_market_id=("ORIGIN_CITY_MARKET_ID",),
        city_name=("ORIGIN_CITY_NAME",),
        state_code=("ORIGIN_STATE", "ORIGIN_STATE_ABR"),
        country_code=("ORIGIN_COUNTRY",),
    ),
    EndpointFields(
        code=("DEST", "DESTINATION", "DEST_AIRPORT"),
        airport_id=("DEST_AIRPORT_ID",),
        airport_seq_id=("DEST_AIRPORT_SEQ_ID",),
        city_market_id=("DEST_CITY_MARKET_ID",),
        city_name=("DEST_CITY_NAME",),
        state_code=("DEST_STATE", "DEST_STATE_ABR"),
        country_code=("DEST_COUNTRY",),
    ),
    EndpointFields(
        code=("AIRPORT_1",),
        airport_id=(),
        airport_seq_id=(),
        city_market_id=(),
        city_name=(),
        state_code=(),
        country_code=(),
    ),
    EndpointFields(
        code=("AIRPORT_2",),
        airport_id=(),
        airport_seq_id=(),
        city_market_id=(),
        city_name=(),
        state_code=(),
        country_code=(),
    ),
)


def _first_column(frame: pd.DataFrame, aliases: Sequence[str]) -> str | None:
    return next((alias for alias in aliases if alias in frame.columns), None)


def _string_series(frame: pd.DataFrame, aliases: Sequence[str]) -> pd.Series:
    column = _first_column(frame, aliases)
    if column is None:
        return pd.Series(pd.NA, index=frame.index, dtype="string")
    values = frame[column].astype("string").str.strip().str.upper()
    return values.mask(values.isin(("", "NAN", "NONE", "<NA>")))


def _numeric_series(frame: pd.DataFrame, aliases: Sequence[str]) -> pd.Series:
    column = _first_column(frame, aliases)
    if column is None:
        return pd.Series(pd.NA, index=frame.index, dtype="Int64")
    return pd.to_numeric(frame[column], errors="coerce").astype("Int64")


def _source_dataset(path: Path) -> str:
    lower_parts = [part.lower() for part in path.parts]
    label = next(
        (
            name
            for name in ("db1b", "t100", "marketing_on_time", "expanded_dataset")
            if name in lower_parts
        ),
        None,
    )
    if label is not None:
        return label
    parent = path.parent.name
    return parent if len(parent) > 0 else "input"


def _year_series(frame: pd.DataFrame, path: Path) -> pd.Series:
    if "YEAR" in frame:
        return pd.to_numeric(frame["YEAR"], errors="coerce").astype("Int64")
    match = re.search(r"(?<!\d)(20\d{2})(?!\d)", path.name)
    value = int(match.group(1)) if match else pd.NA
    return pd.Series(value, index=frame.index, dtype="Int64")


def _endpoint_records(
    frame: pd.DataFrame, path: Path, spec: EndpointFields
) -> pd.DataFrame:
    code_column = _first_column(frame, spec.code)
    id_column = _first_column(frame, spec.airport_id)
    if code_column is None and id_column is None:
        return pd.DataFrame()

    endpoint = pd.DataFrame(
        {
            "input_airport_code": _string_series(frame, spec.code),
            "input_airport_id": _numeric_series(frame, spec.airport_id),
            "input_airport_seq_id": _numeric_series(frame, spec.airport_seq_id),
            "input_city_market_id": _numeric_series(frame, spec.city_market_id),
            "input_city_name": _string_series(frame, spec.city_name),
            "input_state_code": _string_series(frame, spec.state_code),
            "input_country_code": _string_series(frame, spec.country_code),
            "year": _year_series(frame, path),
        }
    )
    endpoint["input_airport_code"] = endpoint["input_airport_code"].where(
        endpoint["input_airport_code"].str.fullmatch(r"[A-Z0-9]{3}", na=False)
    )
    endpoint = endpoint[
        endpoint["input_airport_id"].notna() | endpoint["input_airport_code"].notna()
    ].copy()
    if endpoint.empty:
        return endpoint
    endpoint["source_dataset"] = _source_dataset(path)
    endpoint["source_file"] = str(path)
    identity = [
        "input_airport_code",
        "input_airport_id",
        "input_airport_seq_id",
        "input_city_market_id",
        "input_city_name",
        "input_state_code",
        "input_country_code",
        "year",
        "source_dataset",
        "source_file",
    ]
    return (
        endpoint.groupby(identity, dropna=False, observed=True)
        .size()
        .rename("source_record_count")
        .reset_index()
    )


def _observed_source_pieces(path, chunksize):
    pieces = []
    rows_scanned = 0
    for raw in read_airport_input_chunks(path, chunksize=chunksize):
        rows_scanned += len(raw)
        frame = raw.copy()
        frame.columns = [normalize_column_name(column) for column in frame.columns]
        for spec in ENDPOINTS:
            endpoint = _endpoint_records(frame, path, spec)
            if not endpoint.empty:
                pieces.append(endpoint)
    return pieces, rows_scanned


@dataclass(slots=True, kw_only=True, frozen=True)
class ObservedEvidenceFetch:
    path: Path
    chunksize: int

    def __call__(self) -> tuple[list[pd.DataFrame], int]:
        return _observed_source_pieces(self.path, self.chunksize)


def collect_observed_airports(
    files: Sequence[Path], *, chunksize: int
) -> tuple[pd.DataFrame, int]:
    pieces: list[pd.DataFrame] = []
    rows_scanned = 0
    for index, path in enumerate(files, start=1):
        print(f"[{index}/{len(files)}] Reading {path}", flush=True)
        source_pieces, source_rows = prepared(
            path,
            "airport.evidence",
            {"chunksize": chunksize, "source_path": str(path)},
            ObservedEvidenceFetch(path=path, chunksize=chunksize),
        )
        pieces.extend(source_pieces)
        rows_scanned += source_rows
    if not pieces:
        raise ValueError("The inputs contained no recognizable airport columns.")
    return pd.concat(pieces, ignore_index=True), rows_scanned
