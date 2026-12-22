"""Column names and types of the BTS DB1B Market file, in the order of the real header."""

import pyarrow as pa

_STRING = (
    "Origin OriginCountry OriginStateFips OriginState OriginStateName Dest DestCountry "
    "DestStateFips DestState DestStateName AirportGroup WacGroup TkCarrierGroup "
    "OpCarrierGroup RPCarrier TkCarrier OpCarrier"
).split()
_INT64 = (
    "ItinID MktID OriginAirportID OriginAirportSeqID OriginCityMarketID OriginWac "
    "DestAirportID DestAirportSeqID DestCityMarketID DestWac"
).split()
_INT32 = "MktCoupons Year Quarter MktDistanceGroup ItinGeoType MktGeoType".split()
_FLOAT64 = (
    "TkCarrierChange OpCarrierChange BulkFare Passengers MktFare MktDistance "
    "MktMilesFlown NonStopMiles"
).split()

_TYPES: dict[str, pa.DataType] = {
    **dict.fromkeys(_STRING, pa.string()),
    **dict.fromkeys(_INT64, pa.int64()),
    **dict.fromkeys(_INT32, pa.int32()),
    **dict.fromkeys(_FLOAT64, pa.float64()),
}

HEADER = (
    "ItinID MktID MktCoupons Year Quarter OriginAirportID OriginAirportSeqID "
    "OriginCityMarketID Origin OriginCountry OriginStateFips OriginState OriginStateName "
    "OriginWac DestAirportID DestAirportSeqID DestCityMarketID Dest DestCountry "
    "DestStateFips DestState DestStateName DestWac AirportGroup WacGroup TkCarrierChange "
    "TkCarrierGroup OpCarrierChange OpCarrierGroup RPCarrier TkCarrier OpCarrier BulkFare "
    "Passengers MktFare MktDistance MktDistanceGroup MktMilesFlown NonStopMiles ItinGeoType "
    "MktGeoType"
).split()

DB1B_SCHEMA = pa.schema([pa.field(name, _TYPES[name]) for name in HEADER])
