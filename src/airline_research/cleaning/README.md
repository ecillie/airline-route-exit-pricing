# Cleaning

Turns the raw data into each topic's Parquet tables under
`data/cleaned/TOPIC/`. It reads its [raw data](#raw-data) from the shared
Databricks volume. It downloads nothing from BTS or FRED.

```bash
uv run airline-research clean
uv run airline-research clean --only route_exits
uv run airline-research clean --only thesis_construction
```

## Raw data

A run copies every source its topics need from the volume `workspace.raw.bts`
into a temporary folder. Log in first with `databricks auth login`. All sources
are checked before anything is downloaded. Each source is deleted after the last
topic that needs it.

For `route_exits`, `ulcc` and `business_model`, a source must have every period
of its default [ingest range](../ingestion/README.md#download), with no gap up to
its newest published period:

| Source | Periods it must have |
| --- | --- |
| `t100`, `p12`, `p6`, `p10`, `b43` | 2021 to 2025 |
| `db1b` | 2021Q1 to 2025Q2 |
| `on_time` | 2021-01 to 2025-12 |
| `custom` | the airport distances, one file |

These topics read every published period. `thesis_construction` copies only its
own periods: DB1B 2021Q4 to 2023Q4, T-100 Market 2021 to 2023, GDP and jet fuel.

- A missing period or a wrong checksum stops only the topics that need that
  source.
- A volume that cannot be read ends the run before any topic.

To run without the volume, first ingest to disk:

```bash
uv run airline-research ingest --local-only
```

Then add `--local-only` to `clean` or `all`, which reads every source from
`data/raw/`. In Python, `run_all(raw_folder=...)` in
`airline_research.cleaning.run_all` reads every source from the folder you give,
one folder per source.

## Topics

| Topic | Sources | Writes under `data/cleaned/` |
| --- | --- | --- |
| `route_exits` | `t100`, `on_time` | `route_exits/`: `operator_monthly_routes`, `marketing_monthly_routes`, `marketing_operator_detail` |
| `ulcc` | `t100`, `db1b` | `ulcc/`: `t100_carrier_market_quarters`, `db1b_market_quarters` |
| `business_model` | `t100`, `db1b`, `on_time`, `p12`, `p6`, `p10`, `b43`, `custom` | `business_model/`: `carrier_year_raw_metrics`, `airport_cbd_distance_template` |
| `thesis_construction` | `db1b`, `t100_mark`, `gdp`, `jet_fuel` | `thesis_construction/`: `route_carrier_quarters`, `passengers_by_quarter` |

A plain `clean` leaves out `thesis_construction`; it runs only when named.

## Saving tables

These commands save the cleaned tables of one source in Databricks. They need
the same [login](#raw-data) and do not work with `--local-only`.

```bash
uv run airline-research clean --only on_time
uv run airline-research clean --only t100
uv run airline-research clean --only t100_mark
uv run airline-research clean --only db1b
uv run airline-research clean --only p12
uv run airline-research clean --only p6
uv run airline-research clean --only p10
uv run airline-research clean --only b43
uv run airline-research clean --only airports
uv run airline-research clean --only gdp
uv run airline-research clean --only jet_fuel
uv run airline-research clean --only custom
```

`airports`, `gdp`, `jet_fuel` and `custom` have one raw file each and save one
table. The other sources save one table for each published raw period.

The page on saved tables describes where the
[flight and fare tables](../../../docs/saved-tables.md#cleaned-flight-and-fare-tables)
and the
[other tables](../../../docs/saved-tables.md#cleaned-tables-of-the-other-sources)
go and what they hold.

A saved table is skipped while its raw data has not changed. A change to the
cleaning code does not count, so use `--force` after one to save the tables
again:

```bash
uv run airline-research clean --only db1b --force
```

A period of `on_time`, `t100`, `t100_mark` or `db1b` is refused, and not saved,
when:

- an origin, destination or carrier code is blank or missing,
- a raw row of `on_time`, `t100` or `t100_mark` is an exact duplicate, or
- a `db1b` market ID repeats.

A file of the other eight sources is refused, and not saved, when:

- a value of its
  [key](../../../docs/saved-tables.md#cleaned-tables-of-the-other-sources) is
  blank or missing,
- an airport code of `airports`, or a value of `gdp` or `jet_fuel`, is blank or
  missing, or
- a key repeats.

Any other blank text in these eight is saved as missing.

The command then fails and names what it refused. The other periods of the
source are still saved. It also fails and names any gap: a period missing between
the first and the last published one. A source with no raw file in the raw volume
is an error, and nothing of it is saved. The same holds for `airports`, `gdp`,
`jet_fuel` or `custom` when a second raw file of it is published.

One fault of the raw data is corrected first, so it is not refused. In each 2022
file of `t100` and `t100_mark`, 24 rows of Air Choice One (`3E`), July to
December, have no carrier details. They get those of its January to June rows.

## Defaults

| Topic | Default |
| --- | --- |
| `route_exits` | Undirected airport pairs; T-100 service class `F`; a month is active with at least 1 departure (operator tables also need seats) |
| `ulcc` | Keeps DB1B fares from 20 to 5,000 USD |
| `business_model` | Keeps carrier-years with at least 1,000 departures |
| `business_model` | Leaves the fare blank below 4 DB1B quarters |
| `business_model` | Leaves punctuality blank below 12 On-Time months, counted by operating carrier |
| `thesis_construction` | 2021Q4 to 2023Q4; routes among ALB, SYR, DEN and MCO that touch ALB or SYR |
| `thesis_construction` | Drops DB1B bulk fares, also from the passenger totals; no fare trimming |

## Rules

- A run replaces the tables it writes.
- `thesis_construction` writes nothing when a GDP quarter or a fuel month is missing.
- A failed topic does not stop the others. The command then exits with an error.
- `business_model` needs all eight sources from the volume. From a given folder,
  including with `--local-only`, it needs only `t100`, and measures stay blank
  only for a source absent from that folder.

## CBD distances

`business_model` uses hand-entered distances from each carrier-year's busiest
airports to the city center.

1. Make the airport template. Before any distances are published, this needs
   `--local-only` and T-100 in `data/raw/t100`:

   ```bash
   uv run airline-research clean --only business_model --local-only
   ```

   `airport_cbd_distance_template` lists the airports to fill in.
2. Put the distances in `data/raw/custom/airport_cbd_distances.csv`.
3. Convert the file and clean again:

```bash
uv run airline-research ingest --only custom
uv run airline-research clean --only business_model
```

A carrier-year's average distance stays blank unless all five airports have one.
