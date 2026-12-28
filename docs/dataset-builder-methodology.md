# Flight panel methodology

How the combined flight panel joins On-Time, T-100 Domestic Segment and DB1B
Market data, and how it marks route exits.

## Build

The panel reads On-Time from the shared volume, as the cleaners do, so log in
with `databricks auth login` first. With the sources ingested, make the exit
tables and the business-model scores. Then build the panel.

```bash
uv run airline-research clean --only route_exits
uv run airline-research clean --only business_model
uv run airline-research model --only business_model
uv run airline-research model --only flight_panel
```

To build without Databricks, keep the data local, add `--local-only` to `clean`
and give the panel the raw folder:

```bash
uv run airline-research ingest --local-only
uv run airline-research clean --only route_exits --local-only
uv run airline-research clean --only business_model --local-only
uv run airline-research model --only business_model
uv run airline-research model --only flight_panel --raw-data-dir data/raw
```

- The panel is built only when named. A plain `model` run and `all` leave it
  out.
- The build fetches every published On-Time month from the volume and reads
  `t100` and `db1b` under `data/raw`. With `--raw-data-dir`, it reads all three
  under that folder and needs no login. It stops if a period below is missing.
- It writes `data/models/flight_panel/flight_panel.parquet`. The quarter columns
  (`year_quarter`, `year_quarter_exit` and `year_quarter_return`) are text such
  as `2023Q1`.
- It writes these under `outputs/flight_panel/`:
  - `diagnostics.json`: row counts and match rates.
  - `coverage_diagnostics.xlsx`: match coverage by carrier and by quarter, and a
    summary of affected events.
  - `affected_observations.parquet`: the affected rows.
- `carrier_type` (`lcc`, `hybrid`, `legacy` or `unclassified`) comes from the
  business-model scores.

## Options

| Option | Default |
| --- | --- |
| `--raw-data-dir` | `data/raw`, with On-Time from the shared volume. Applies to flights only |
| `--score-path` | `data/models/business_model/carrier_spectrum_scores.parquet` |
| `--output-path` | `data/models/flight_panel/flight_panel.parquet`. Must end in `.parquet` |
| `--diagnostics-dir` | `outputs/flight_panel` |

## Join

The key is airport pair (either direction), year, quarter and marketing carrier.

| Source | Periods | Carrier in the source | Supplies |
| --- | --- | --- | --- |
| On-Time | 2021-01 to the newest month | Marketing and operating | Base rows, flight counts, cancellations |
| T-100 | 2021 to 2025 | Operating | Departures, seats, passengers, distance, payload |
| DB1B | 2021 Q1 to 2025 Q2 | Ticketing | Passengers, fare, distance |

- T-100 and DB1B left-join one-to-one onto the On-Time rows.
- `t100_matched` and `db1b_matched` record whether each source matched.
- A cancelled On-Time flight counts as scheduled, not as performed.
- `uv run airline-research clean --only flights` writes the joined sources
  alone to `data/cleaned/flights/route_quarters.parquet`.
- T-100 ends in 2025 and DB1B in 2025 Q2. The 2026 rows stay with blank T-100
  and DB1B fields, and `t100_matched` and `db1b_matched` are 0.
- The last quarter can be partial. When the newest On-Time month is not March,
  June, September or December, that quarter's rows count only the months read.
  The rows stay, and the build logs a warning.

## T-100 operator attribution

T-100 names the operator, so regional affiliates must be mapped to the marketing
brand. On-Time supplies the mapping for each route, quarter and operator.

- T-100 totals are split among marketing carriers by their shares of performed
  flights, or of scheduled flights when none were performed.
- An operator with no On-Time match keeps its own code and all of its totals.
- Distance and payload are means. Combining operators weights them by performed
  departures, or by scheduled departures where none were performed.
- `t100_direct_departures`, `t100_crosswalk_departures`,
  `t100_unmapped_departures` and `t100_attribution_method` record how each row
  was attributed.

## DB1B fares and coverage

- Only one-coupon markets are kept, so connecting itineraries stay out of the
  nonstop airport-pair rows.
- `avg_fare` is the passenger-weighted mean market fare.
- DB1B ends at 2025 Q2. Later rows stay in the panel without fares and have
  `db1b_in_coverage = 0`.

## Route exits

The build runs the route-exit model for marketing carriers with its default
settings, which rewrites `data/models/route_exits/exit_events_marketing.parquet`.
Exits come from `data/cleaned/route_exits`, even when `--raw-data-dir` is given.

- Exit details attach to every row with the same route and carrier.
- `affected` is 1 from the quarter the exit begins through the quarter before
  service returns. Without a return, it stays 1 in every later quarter.
- The join allows one exit event per route and carrier. A second one stops the
  build.
