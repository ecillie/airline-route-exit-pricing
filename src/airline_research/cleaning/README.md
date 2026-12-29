# Cleaning

Turns the raw data into each topic's Parquet tables under
`data/cleaned/TOPIC/`. It reads [On-Time](#on-time) from the shared Databricks
volume and the other sources from `data/raw/`. It downloads nothing from BTS or
FRED.

```bash
uv run airline-research clean
uv run airline-research clean --only route_exits
uv run airline-research clean --only thesis_construction
```

## On-Time

`route_exits`, `business_model` and `flights` read On-Time. One run copies every
published month from the volume `workspace.raw.bts` into a temporary folder that
those topics share, then removes it. Log in first with `databricks auth login`.
These topics fail if the volume cannot be read, has no published month, or lacks
a month from 2021-01 through 2025-12 or through its newest, if that is later.

To run without the volume, first ingest On-Time to disk:

```bash
uv run airline-research ingest --only on_time --local-only
```

Then add `--local-only` to `clean` or `all`, which reads `data/raw/on_time`. In Python, `run_all(raw_folder=...)` in
`airline_research.cleaning.run_all` reads On-Time from `on_time` under the folder
you give, and the other sources from the same folder.

## Topics

| Topic | Sources | Writes under `data/cleaned/` |
| --- | --- | --- |
| `route_exits` | `t100`, `on_time` | `route_exits/`: `operator_monthly_routes`, `marketing_monthly_routes`, `marketing_operator_detail` |
| `ulcc` | `t100`, `db1b` | `ulcc/`: `t100_carrier_market_quarters`, `db1b_market_quarters` |
| `business_model` | `t100`, `db1b`, `on_time`, `p12`, `p6`, `p10`, `b43`, `custom` | `business_model/`: `carrier_year_raw_metrics`, `airport_cbd_distance_template` |
| `flights` | `on_time`, `t100`, `db1b` | `flights/`: `route_quarters` |
| `thesis_construction` | `db1b`, `t100_mark`, `gdp`, `jet_fuel` | `thesis_construction/`: `route_carrier_quarters`, `passengers_by_quarter` |

A plain `clean` leaves out `thesis_construction`; it runs only when named.

## Defaults

| Topic | Default |
| --- | --- |
| `route_exits` | Undirected airport pairs; T-100 service class `F`; a month is active with at least 1 departure (operator tables also need seats) |
| `ulcc` | Keeps DB1B fares from 20 to 5,000 USD |
| `business_model` | Keeps carrier-years with at least 1,000 departures |
| `business_model` | Leaves the fare blank below 4 DB1B quarters |
| `business_model` | Leaves punctuality blank below 12 On-Time months, counted by operating carrier |
| `flights` | On-Time from 2021-01 to the newest month, T-100 for 2021 to 2025, DB1B for 2021Q1 to 2025Q2 |
| `thesis_construction` | 2021Q4 to 2023Q4; routes among ALB, SYR, DEN and MCO that touch ALB or SYR |
| `thesis_construction` | Drops DB1B bulk fares, also from the passenger totals; no fare trimming |

`route_exits`, `ulcc` and `business_model` read every period their sources hold.
The `flights` rows for 2026 have blank T-100 and DB1B fields. The last quarter
can be partial: when the newest On-Time month does not end a quarter, its rows
count only the months read, and the run logs a warning.

## Rules

- A run replaces the tables it writes.
- `thesis_construction` writes nothing when a GDP quarter or a fuel month is missing.
- A failed topic does not stop the others. The command then exits with an error.
- `business_model` needs only `t100`. Measures from an absent source folder stay
  blank.

## CBD distances

`business_model` uses hand-entered distances from each carrier-year's busiest
airports to the city center.

1. Run cleaning. `airport_cbd_distance_template` lists the airports to fill in.
2. Put the distances in `data/raw/custom/airport_cbd_distances.csv`.
3. Convert the file and clean again:

```bash
uv run airline-research ingest --only custom
uv run airline-research clean --only business_model
```

A carrier-year's average distance stays blank unless all five airports have one.
