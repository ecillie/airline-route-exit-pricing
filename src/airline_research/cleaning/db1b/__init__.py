"""DB1B Market cleaner: ingested rows and types under cleaned column names."""

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from ...ingestion.db1b import DB1B_SCHEMA, read_db1b

_SNAKE_CASE = {
    "ItinID": "itin_id",
    "MktID": "mkt_id",
    "MktCoupons": "mkt_coupons",
    "Year": "year",
    "Quarter": "quarter",
    "OriginAirportID": "origin_airport_id",
    "OriginAirportSeqID": "origin_airport_seq_id",
    "OriginCityMarketID": "origin_city_market_id",
    "Origin": "origin",
    "OriginCountry": "origin_country",
    "OriginStateFips": "origin_state_fips",
    "OriginState": "origin_state_abr",
    "OriginStateName": "origin_state_nm",
    "OriginWac": "origin_wac",
    "DestAirportID": "dest_airport_id",
    "DestAirportSeqID": "dest_airport_seq_id",
    "DestCityMarketID": "dest_city_market_id",
    "Dest": "dest",
    "DestCountry": "dest_country",
    "DestStateFips": "dest_state_fips",
    "DestState": "dest_state_abr",
    "DestStateName": "dest_state_nm",
    "DestWac": "dest_wac",
    "AirportGroup": "airport_group",
    "WacGroup": "wac_group",
    "TkCarrierChange": "tk_carrier_change",
    "TkCarrierGroup": "tk_carrier_group",
    "OpCarrierChange": "op_carrier_change",
    "OpCarrierGroup": "op_carrier_group",
    "RPCarrier": "reporting_carrier",
    "TkCarrier": "carrier",
    "OpCarrier": "operating_carrier",
    "BulkFare": "bulk_fare",
    "Passengers": "passengers",
    "MktFare": "mkt_fare",
    "MktDistance": "mkt_distance",
    "MktDistanceGroup": "mkt_distance_group",
    "MktMilesFlown": "mkt_miles_flown",
    "NonStopMiles": "non_stop_miles",
    "ItinGeoType": "itin_geo_type",
    "MktGeoType": "mkt_geo_type",
}
# Keyed by the schema so that a column added there cannot pass through under its BTS name.
_CLEANED = {name: _SNAKE_CASE[name] for name in DB1B_SCHEMA.names}
_BTS = {cleaned: name for name, cleaned in _CLEANED.items()}


def load_db1b(folder: Path, period: str, *, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Return all rows of one ingested quarter, with only ``columns`` (cleaned names) if given."""
    wanted = None
    if columns is not None:
        unknown = [name for name in columns if name not in _BTS]
        if unknown:
            raise ValueError(f"Unknown DB1B columns: {unknown}")
        wanted = [_BTS[name] for name in columns]
    return read_db1b(folder, [period], wanted).rename(columns=_CLEANED)
