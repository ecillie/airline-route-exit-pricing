# Ingestion

Downloads the raw BTS and FRED data, converts it to Parquet and saves it in the
shared Databricks volume. With the volume, only the airport distances CSV stays
in the raw folder, `data/raw/`. With `--local-only`, the data is kept there
instead, one folder per source. Only this stage downloads from BTS and FRED;
`all` does not run it.

## Download

```bash
uv run airline-research ingest                  # every source that keeps data
uv run airline-research ingest --only on_time   # one source
uv run airline-research ingest --only t100 --start-year 2023 --end-year 2024
uv run airline-research ingest --only db1b --force   # download again
uv run airline-research ingest --only thesis_construction
uv run airline-research ingest --local-only     # without the volume
```

| Source | Data | Default range |
| --- | --- | --- |
| `on_time` | Marketing Carrier On-Time | 2021-01 to the latest published month |
| `t100` | T-100 Domestic Segment | 2021 to 2025 |
| `t100_mark` | T-100 Domestic Market | 2021 to 2023 |
| `db1b` | DB1B Market | 2021Q1 to 2025Q2 |
| `p12`, `p6`, `p10`, `b43` | Form 41 schedules P-12, P-6, P-10, B-43 | 2021 to 2025 |
| `airports` | BTS airports master coordinate table | one file |
| `gdp` | FRED quarterly GDP, as published on 2025-12-01 | one file |
| `jet_fuel` | FRED monthly jet fuel price index | one file |
| `custom` | Airport-to-city distances, from your CSV | one file |
| `thesis_construction` | The thesis table's inputs (below) | fixed |

- `--start-year`, `--end-year` and `--force` need `--only`. The year options
  work only on sources with a range.
- A year you leave out keeps its default. For `db1b`, `--end-year 2025` asks for
  all four quarters, past the default end of 2025Q2.
- `--force` covers the default range unless you give years.
- `--root` names the raw folder. With the volume, it only says where the
  distances CSV is.
- A network or bad-response error is tried three times. A failed source does not
  stop the later ones, and the command exits with an error at the end.

## Databricks volume

`ingest` and `thesis` use the volume `workspace.raw.bts` by default. They check
the login before any download and stop if the volume cannot be read; log in with
`databricks auth login`. `--local-only` keeps everything on disk. The layout is
in [the shared format](../../../docs/shared-raw-data.md).

With the volume, every source is downloaded to a temporary folder, uploaded and
deleted; for `custom`, your CSV is converted there instead. Only the airport
distances CSV stays in the raw folder.

- Each period is uploaded and deleted before the next one starts. A run that
  stops keeps the periods already uploaded.
- A period already in the volume is skipped, even if its source has since revised
  it. `--force` downloads it again and replaces the volume copy. The old volume
  copy is lost. If a forced download fails, the volume copy is kept.
- `gdp` is also fetched again when the as-of date in the code changes.
- Parquet files left in the raw folder by a `--local-only` run are neither read,
  uploaded nor deleted.
- [Cleaning](../cleaning/README.md#raw-data) reads the sources from the volume.

`on_time` comes from the BTS Marketing Carrier On-Time monthly zips:

- Each run asks BTS which month is the newest.
- With `--local-only`, the months are kept in `data/raw/on_time`.

For `custom`:

- The result is uploaded when the volume has no copy. An edited CSV replaces the
  volume copy without `--force`.
- An unchanged CSV is reported as reused, and nothing is uploaded.
- The CSV itself is never uploaded.

## Monthly job

`.github/workflows/monthly-ingest.yml` runs `ingest --only on_time` on the 15th of
each month, and can be started by hand from the Actions tab. It logs in with the
`DATABRICKS_HOST`, `DATABRICKS_CLIENT_ID` and `DATABRICKS_CLIENT_SECRET`
repository secrets. GitHub runs the schedule only from the default branch.

## Thesis inputs

`--only thesis_construction` makes sure the thesis table's inputs are saved:
`db1b` 2021Q4 to 2023Q4, `t100_mark` 2021 to 2023, `gdp` and `jet_fuel`.

- With the volume, it publishes the listed periods the volume lacks and keeps
  none on disk. A network or bad-response error gives each input three attempts.
- With `--local-only`, each input goes to that source's folder under
  `data/raw/`, and saved periods are skipped. It has no data folder of its own.
- It runs only when named, so a run of every source downloads nothing twice.
- An input that fails is named in the error and does not stop the others.
- It takes no year options and no `--force`; force the input's own source.

## Airport-to-city distances

This CSV is maintained by hand; nothing downloads it. Put it at
`data/raw/custom/airport_cbd_distances.csv`, then ingest it:

```bash
uv run airline-research ingest --only custom
```

- The header must be exactly these columns, in this order: `carrier`,
  `carrier_name`, `year`, `airport`, `airport_rank`, `departures`,
  `distance_to_cbd_miles`, `notes`, `cbd_name`, `distance_method`,
  `source_url`.
- Ingest again after every edit.
- A rejected CSV leaves the saved distances as they were.
- Without the CSV, `ingest` keeps the volume copy. If the volume has none, it
  reports a failure for `custom`.

With `--local-only`:

- `ingest` saves the distances as Parquet beside the CSV, with a manifest.
- Reading the distances fails if the CSV has changed since it was ingested.
- Without the CSV, `ingest` keeps the saved Parquet, and reports a failure for
  `custom` if there is none. The distances are read from the Parquet, which must
  match the SHA-256 in its manifest.

## Storage rules

These cover the files under `data/raw/` in `--local-only` runs.

- Each source folder has a `manifest.json` with each period's file, row count,
  SHA-256, source URL and download time.
- A downloaded period is skipped only when it is in the manifest and its file
  matches the recorded SHA-256. `custom` is converted on every run.
- A period file is built under a temporary name and moved into place when it is
  complete. It is recorded only after conversion succeeds.
- The manifest is replaced in one step. If that write fails, the previous period
  file and manifest are kept.
- `--force` removes each period's file just before downloading it again, so a
  failed download leaves that period missing until the next run. For
  `airports`, the old file stays until the new one is ready.
