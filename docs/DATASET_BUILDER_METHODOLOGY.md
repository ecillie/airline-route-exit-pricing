# Dataset-builder methodology

The combined panel joins On-Time, T-100 Domestic Segment, and DB1B Market data on a direction-neutral airport pair, year, quarter, and marketing carrier. On-Time supplies the route-quarter-marketing-carrier base. T-100 and DB1B join one-to-one at that key, and the merge records whether each source matched. Source files are cleaned before concatenation to limit peak memory use.

## T-100 operator attribution

T-100 identifies the airline operating a flight, while On-Time and DB1B identify the marketed or ticketed brand. Regional affiliates therefore need an operator-to-marketing crosswalk. For each route-quarter-operator, T-100 totals are allocated among marketing carriers by their shares of performed On-Time flights. When all flights were cancelled, scheduled-flight shares provide the fallback. Direct, crosswalk, and unmapped departures remain separately visible in the output audit columns.

Departures, seats, passengers, and other totals are allocated by those shares. Distance and payload are means, so their route-quarter-carrier averages use performed departures as weights, falling back to scheduled departures for rows with no performed service.

## DB1B fares and source coverage

DB1B is restricted to one-coupon markets before aggregation. This keeps connecting itineraries from adding duplicate rows to the nonstop airport-pair merge key. The ticketing carrier identifies the brand, and market fares are averaged with passenger weights.

The input matrix reads T-100 and On-Time through 2025, but DB1B fare coverage ends at 2025 Q2. Missing later fares are structural missing values; they do not truncate the flight panel or the other sources.

## On-Time normalization

The reader accepts common BTS header variants and strips surrounding header whitespace. Quarter is derived from month when absent. A source row normally represents one scheduled flight; a provided `Flights` field replaces that unit count. Cancelled rows remain scheduled flights but do not count as performed service. The reader can return route-quarter marketing totals alone or the operator detail needed for the T-100 crosswalk.

The ZIP fallback reads the first CSV member, selects requested columns after normalizing header whitespace, and raises for missing required columns or a ZIP without CSV. Optional quarter, flight-count, and distance fields may be derived or omitted when absent. Managed sources use the retained Parquet source records through the gathering reader.

## Exit-period attribution

The combined panel attaches monthly route-exit details to quarterly flight
observations. Its affected-period flag begins in the exit quarter and runs
through the quarter before service returns. Monthly dates are converted into
year, quarter, and quarterly-period keys before that match. The final build
writes merge-coverage and affected-observation diagnostics alongside the panel.
