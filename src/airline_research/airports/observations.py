"""Collect observed airport identity evidence from input sources."""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass

import pandas as pd

from ..ingestion.db1b.reader import read_db1b
from ..ingestion.t100.reader import read_t100
from ..storage import DATA_NAME
from ..util.paths import volume_dir
from .source_service import AirportSource

T100_COLUMNS = (
    "YEAR",
    "ORIGIN",
    "ORIGIN_AIRPORT_ID",
    "ORIGIN_AIRPORT_SEQ_ID",
    "ORIGIN_CITY_MARKET_ID",
    "ORIGIN_CITY_NAME",
    "ORIGIN_STATE_ABR",
    "DEST",
    "DEST_AIRPORT_ID",
    "DEST_AIRPORT_SEQ_ID",
    "DEST_CITY_MARKET_ID",
    "DEST_CITY_NAME",
    "DEST_STATE_ABR",
)
DB1B_COLUMNS = (
    "Year",
    "Origin",
    "OriginAirportID",
    "OriginAirportSeqID",
    "OriginCityMarketID",
    "OriginState",
    "OriginCountry",
    "Dest",
    "DestAirportID",
    "DestAirportSeqID",
    "DestCityMarketID",
    "DestState",
    "DestCountry",
)
SOURCE_READERS = {
    "t100": (read_t100, T100_COLUMNS),
    "db1b": (read_db1b, DB1B_COLUMNS),
}

logger = logging.getLogger(__name__)


def normalize_column_name(value: object) -> str:
    """Upper-snake a column name, splitting camelCase (DB1B ``OriginAirportID``)."""
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(value).strip())
    return re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_")


@dataclass(slots=True, frozen=True)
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
        code=("ORIGIN",),
        airport_id=("ORIGIN_AIRPORT_ID",),
        airport_seq_id=("ORIGIN_AIRPORT_SEQ_ID",),
        city_market_id=("ORIGIN_CITY_MARKET_ID",),
        city_name=("ORIGIN_CITY_NAME",),
        state_code=("ORIGIN_STATE", "ORIGIN_STATE_ABR"),
        country_code=("ORIGIN_COUNTRY",),
    ),
    EndpointFields(
        code=("DEST",),
        airport_id=("DEST_AIRPORT_ID",),
        airport_seq_id=("DEST_AIRPORT_SEQ_ID",),
        city_market_id=("DEST_CITY_MARKET_ID",),
        city_name=("DEST_CITY_NAME",),
        state_code=("DEST_STATE", "DEST_STATE_ABR"),
        country_code=("DEST_COUNTRY",),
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


def _year_series(frame: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(frame["YEAR"], errors="coerce").astype("Int64")


def _endpoint_records(
    frame: pd.DataFrame, label: str, source_file: str, spec: EndpointFields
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
            "year": _year_series(frame),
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
    endpoint["source_dataset"] = label
    endpoint["source_file"] = source_file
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


def _observed_period_pieces(
    source: AirportSource, period: str, chunksize: int
) -> tuple[list[pd.DataFrame], int]:
    read, columns = SOURCE_READERS[source.label]
    source_file = f"{volume_dir(source.label, period)}/{DATA_NAME}"
    raw = read(source.folder, [period], columns)
    raw.columns = [normalize_column_name(column) for column in raw.columns]
    pieces = []
    for start in range(0, len(raw), chunksize):
        frame = raw.iloc[start : start + chunksize]
        for spec in ENDPOINTS:
            endpoint = _endpoint_records(frame, source.label, source_file, spec)
            if not endpoint.empty:
                pieces.append(endpoint)
    return pieces, len(raw)


def collect_observed_airports(
    sources: Sequence[AirportSource], *, chunksize: int
) -> tuple[pd.DataFrame, int]:
    jobs = [(source, period) for source in sources for period in source.periods]
    pieces: list[pd.DataFrame] = []
    rows_scanned = 0
    for index, (source, period) in enumerate(jobs, start=1):
        logger.info(
            "[%d/%d] Reading %s %s from %s",
            index,
            len(jobs),
            source.label,
            period,
            source.folder,
        )
        period_pieces, period_rows = _observed_period_pieces(source, period, chunksize)
        pieces.extend(period_pieces)
        rows_scanned += period_rows
    if not pieces:
        raise ValueError("The inputs contained no recognizable airport columns.")
    return pd.concat(pieces, ignore_index=True), rows_scanned
