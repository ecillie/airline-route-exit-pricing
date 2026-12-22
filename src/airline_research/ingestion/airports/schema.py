"""Column names and types of the BTS airports master coordinate file, in real header order."""

import pyarrow as pa

_INT64 = (
    "AIRPORT_SEQ_ID AIRPORT_ID AIRPORT_WAC CITY_MARKET_ID AIRPORT_IS_CLOSED AIRPORT_IS_LATEST"
).split()
_FLOAT64 = "LATITUDE LONGITUDE".split()

HEADER = (
    "AIRPORT_SEQ_ID AIRPORT_ID AIRPORT DISPLAY_AIRPORT_NAME DISPLAY_AIRPORT_CITY_NAME_FULL "
    "AIRPORT_WAC AIRPORT_COUNTRY_NAME AIRPORT_COUNTRY_CODE_ISO AIRPORT_STATE_NAME "
    "AIRPORT_STATE_CODE AIRPORT_STATE_FIPS CITY_MARKET_ID DISPLAY_CITY_MARKET_NAME_FULL "
    "LATITUDE LONGITUDE UTC_LOCAL_TIME_VARIATION AIRPORT_START_DATE AIRPORT_THRU_DATE "
    "AIRPORT_IS_CLOSED AIRPORT_IS_LATEST"
).split()


def _type(name: str) -> pa.DataType:
    if name in _INT64:
        return pa.int64()
    if name in _FLOAT64:
        return pa.float64()
    return pa.string()


MASTER_SCHEMA = pa.schema([pa.field(name, _type(name)) for name in HEADER])
