# Saved tables

This is where this repository saves the cleaned tables and datasets it derives
from the [shared raw data](shared-raw-data.md), and what it records about each.

Only this repository writes and reads these volumes. It can save the
[cleaned flight and fare tables](#cleaned-flight-and-fare-tables) here. The
tables of the cleaning step D7 (#76) are not saved: nothing saves them yet.

## Location and layout

Cleaned tables go in the Databricks volume
`workspace.airline_route_exit.cleaned`, and datasets in
`workspace.airline_route_exit.datasets`. Each table file is Parquet, compressed
with zstd, with its record beside it.

A large cleaned table has one file and one record for each period. A small one
is a single file with a single record:

```text
cleaned/
  <source>/              a large table
    period=<p>/
      data.parquet
      record.json
  <source>/              a small table
    data.parquet
    record.json
```

A dataset table has no period folders:

```text
datasets/
  <dataset>/
    <table>/
      data.parquet
      record.json
```

The names `<source>`, `<p>`, `<dataset>` and `<table>` use only letters, digits,
`_` and `-`. No record covers all the periods of a table together.

## Cleaned flight and fare tables

The `clean --only` command with a source name saves these four large tables in
`cleaned/`, with one cleaned table for each raw period. The
[cleaning README](../src/airline_research/cleaning/README.md#saving-flight-and-fare-tables)
gives the commands and says when a period is skipped or refused.

| Table | One period is | Published raw periods on 2026-12-31 | Columns |
| --- | --- | --- | --- |
| `on_time` | a month | 70 months, 2021-01 to 2026-10 | 12, listed below |
| `t100` | a year | 5 years, 2021 to 2025 | Every raw column, under the names in the [T-100 cleaner](../src/airline_research/cleaning/t100/cleaner.py) |
| `t100_mark` | a year | 3 years, 2021 to 2023 | Every raw column, under the names in the [T-100 cleaner](../src/airline_research/cleaning/t100/cleaner.py) |
| `db1b` | a quarter | 18 quarters, 2021Q1 to 2025Q2 | Every raw column, under the names in the [DB1B cleaner](../src/airline_research/cleaning/db1b/cleaner.py) |

A published raw period is not necessarily saved here yet.

The columns of `on_time` are `year`, `month`, `marketing_carrier`,
`operating_carrier`, `origin`, `dest`, `dep_delay_new`, `dep_del15`,
`arr_delay_new`, `arr_del15`, `cancelled` and `diverted`.

### Text columns are categories

Every text column is stored as a pandas category. Watch for two traps:

| Trap | Remedy |
| --- | --- |
| Grouping by a category can add rows for codes that are absent from the data | Pass `observed=True` to `groupby` |
| `pd.concat` of periods with different categories gives plain text | Convert the column back with `astype("category")`, or use `pandas.api.types.union_categoricals` |

### Trial save

One period of each source was saved on 2026-12-31 from a 16 GB Mac. Each time
covers downloading, cleaning, uploading and checking the period. All four read
back with the row count of the raw file.

| Table | Period | Rows | Columns | Size | Time |
| --- | --- | --- | --- | --- | --- |
| `db1b` | 2025Q2 | 8,450,420 | 41 | 114.7 MB | 78 s |
| `on_time` | 2026-10 | 686,950 | 12 | 1.8 MB | 11 s |
| `t100` | 2022 | 408,432 | 45 | 12.7 MB | 7 s |
| `t100_mark` | 2022 | 249,808 | 36 | 7.0 MB | 5 s |

The DB1B quarter used 2.9 GB of memory at its peak.

## record.json

`record.json` is one JSON object that describes the `data.parquet` beside it.
Its fields are those of `TableRecord` in
[`table_storage.py`](../src/airline_research/table_storage.py).

| Field | Type | Holds |
| --- | --- | --- |
| `file` | string | The data file's name, `data.parquet` |
| `rows` | integer | The number of rows in the data file |
| `sha256` | string | SHA-256 of the data file, in hex |
| `inputs` | array of objects | The folders the table was built from, as given when it was saved; may be empty |
| `saved_at` | string | When it was saved, in UTC, ISO 8601 to the second, such as `2024-11-02T14:03:05+00:00` |

Each object in `inputs` has these fields:

| Field | Type | Holds |
| --- | --- | --- |
| `folder` | string | The volume folder of the input |
| `sha256` | string | SHA-256 of the data that folder held when the table was built from it, in hex |

## Saving and reading

A save is refused, and nothing is uploaded, when:

- the folder is not a cleaned or dataset table folder as laid out above, or
- Parquet cannot hold the table unchanged.

Saving a table again replaces it in place; no earlier version is kept. The data
is uploaded first, read back and checked, and `record.json` is written last. If
the data read back does not match what was uploaded, the save fails and writes no
record. The table then cannot be read until it is saved again.

A read is refused when the folder has no record, or when the SHA-256 of the data
differs from the `sha256` in the record. So a save that stops for any other
reason after replacing the data but before writing the new record can also leave
a table that cannot be read until it is saved again.

## Changed inputs

A saved table is out of date when one of its recorded inputs has changed: the
input's folder has no `record.json`, or its record has another SHA-256. The check
downloads only records.

It looks only at the recorded inputs. A raw period published after the save is
not reported as a changed input.

## Access from GitHub

The monthly GitHub job has access to the raw volume only. Before it can save
here, it needs `USE SCHEMA` on `workspace.airline_route_exit` and `READ VOLUME`
and `WRITE VOLUME` on its `cleaned` and `datasets` volumes.
