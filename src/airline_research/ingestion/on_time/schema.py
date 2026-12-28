"""Column names and types of the BTS Marketing Carrier On-Time file, in real header order."""

import pyarrow as pa

HEADER = (
    "YEAR MONTH MKT_UNIQUE_CARRIER OP_UNIQUE_CARRIER ORIGIN DEST DEP_DELAY_NEW DEP_DEL15 "
    "ARR_DELAY_NEW ARR_DEL15 CANCELLED DIVERTED"
).split()

_INT32 = "YEAR MONTH".split()
_STRING = "MKT_UNIQUE_CARRIER OP_UNIQUE_CARRIER ORIGIN DEST".split()
_FLOAT64 = "DEP_DELAY_NEW DEP_DEL15 ARR_DELAY_NEW ARR_DEL15 CANCELLED DIVERTED".split()

_TYPES: dict[str, pa.DataType] = {
    **dict.fromkeys(_INT32, pa.int32()),
    **dict.fromkeys(_STRING, pa.string()),
    **dict.fromkeys(_FLOAT64, pa.float64()),
}

ON_TIME_SCHEMA = pa.schema([pa.field(name, _TYPES[name]) for name in HEADER])

MARKETING_HEADER = (
    "Year Quarter Month DayofMonth DayOfWeek FlightDate Marketing_Airline_Network "
    "Operated_or_Branded_Code_Share_Partners DOT_ID_Marketing_Airline "
    "IATA_Code_Marketing_Airline Flight_Number_Marketing_Airline "
    "Originally_Scheduled_Code_Share_Airline DOT_ID_Originally_Scheduled_Code_Share_Airline "
    "IATA_Code_Originally_Scheduled_Code_Share_Airline "
    "Flight_Num_Originally_Scheduled_Code_Share_Airline Operating_Airline "
    "DOT_ID_Operating_Airline IATA_Code_Operating_Airline Tail_Number "
    "Flight_Number_Operating_Airline OriginAirportID OriginAirportSeqID OriginCityMarketID "
    "Origin OriginCityName OriginState OriginStateFips OriginStateName OriginWac DestAirportID "
    "DestAirportSeqID DestCityMarketID Dest DestCityName DestState DestStateFips DestStateName "
    "DestWac CRSDepTime DepTime DepDelay DepDelayMinutes DepDel15 DepartureDelayGroups "
    "DepTimeBlk TaxiOut WheelsOff WheelsOn TaxiIn CRSArrTime ArrTime ArrDelay ArrDelayMinutes "
    "ArrDel15 ArrivalDelayGroups ArrTimeBlk Cancelled CancellationCode Diverted CRSElapsedTime "
    "ActualElapsedTime AirTime Flights Distance DistanceGroup CarrierDelay WeatherDelay "
    "NASDelay SecurityDelay LateAircraftDelay FirstDepTime TotalAddGTime LongestAddGTime "
    "DivAirportLandings DivReachedDest DivActualElapsedTime DivArrDelay DivDistance Div1Airport "
    "Div1AirportID Div1AirportSeqID Div1WheelsOn Div1TotalGTime Div1LongestGTime Div1WheelsOff "
    "Div1TailNum Div2Airport Div2AirportID Div2AirportSeqID Div2WheelsOn Div2TotalGTime "
    "Div2LongestGTime Div2WheelsOff Div2TailNum Div3Airport Div3AirportID Div3AirportSeqID "
    "Div3WheelsOn Div3TotalGTime Div3LongestGTime Div3WheelsOff Div3TailNum Div4Airport "
    "Div4AirportID Div4AirportSeqID Div4WheelsOn Div4TotalGTime Div4LongestGTime Div4WheelsOff "
    "Div4TailNum Div5Airport Div5AirportID Div5AirportSeqID Div5WheelsOn Div5TotalGTime "
    "Div5LongestGTime Div5WheelsOff Div5TailNum Duplicate"
).split()

_MARKETING_INT64 = (
    "Year Quarter Month DayofMonth DayOfWeek DOT_ID_Marketing_Airline "
    "Flight_Number_Marketing_Airline DOT_ID_Originally_Scheduled_Code_Share_Airline "
    "Flight_Num_Originally_Scheduled_Code_Share_Airline DOT_ID_Operating_Airline "
    "Flight_Number_Operating_Airline OriginAirportID OriginAirportSeqID OriginCityMarketID "
    "OriginStateFips OriginWac DestAirportID DestAirportSeqID DestCityMarketID DestStateFips "
    "DestWac CRSDepTime CRSArrTime DistanceGroup DivAirportLandings"
).split()

_MARKETING_STRING = (
    "FlightDate Marketing_Airline_Network Operated_or_Branded_Code_Share_Partners "
    "IATA_Code_Marketing_Airline Originally_Scheduled_Code_Share_Airline "
    "IATA_Code_Originally_Scheduled_Code_Share_Airline Operating_Airline "
    "IATA_Code_Operating_Airline Tail_Number Origin OriginCityName OriginState OriginStateName "
    "Dest DestCityName DestState DestStateName DepTimeBlk ArrTimeBlk CancellationCode "
    "Div1Airport Div1TailNum Div2Airport Div2TailNum Div3Airport Div3TailNum Div4Airport "
    "Div4TailNum Div5Airport Div5TailNum Duplicate"
).split()

_MARKETING_TYPES: dict[str, pa.DataType] = {
    **dict.fromkeys(MARKETING_HEADER, pa.float64()),
    **dict.fromkeys(_MARKETING_INT64, pa.int64()),
    **dict.fromkeys(_MARKETING_STRING, pa.string()),
}

MARKETING_SCHEMA = pa.schema([pa.field(name, _MARKETING_TYPES[name]) for name in MARKETING_HEADER])
