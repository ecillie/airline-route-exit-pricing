# Ingestion

Downloads the raw BTS and FRED data, converts it to Parquet and saves it in the
shared Databricks volume. Sources other than On-Time also keep a copy under
`data/raw/`, one folder per source. Only this stage downloads from BTS and FRED;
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
- A network or bad-response error is tried three times. A failed source does not
  stop the later ones, and the command exits with an error at the end.

## Databricks volume

`ingest` and `thesis` use the volume `workspace.raw.bts` by default. They check
the login before any download and stop if the volume cannot be read; log in with
`databricks auth login`. `--local-only` keeps everything on disk. The layout is
in [the shared format](../../../docs/shared-raw-data.md).

`on_time` comes from the BTS Marketing Carrier On-Time monthly zips:

- Each run asks BTS which month is the newest.
- A month the volume lacks is downloaded, uploaded and deleted before the next
  one starts, so none is kept under `data/raw/`. A run that stops keeps the
  months already uploaded.
- A month already in the volume is skipped, even if BTS has since revised it.
  `--only on_time --force` downloads it again and replaces the volume copy.
- [Cleaning](../cleaning/README.md#raw-data) reads the months from the volume.
- With `--local-only`, the months are kept in `data/raw/on_time` instead.

For every other source:

- Periods in the volume that are missing on disk are restored from it, so they
  are not downloaded again.
- Periods on disk that the volume lacks are uploaded.
- A period whose data differs between disk and volume fails that source.
  `--force` downloads it again and replaces the volume copy. The old volume copy
  is lost. `--force` covers the default range unless you give years.
- `custom` is different. With the CSV present, an edited CSV replaces the volume
  copy without `--force`. The CSV itself is never uploaded. With no CSV, a
  difference between the Parquet on disk and in the volume is not fixed by
  `--force`; restore the CSV.

## Monthly job

`.github/workflows/monthly-ingest.yml` runs `ingest --only on_time` on the 15th of
each month, and can be started by hand from the Actions tab. It logs in with the
`DATABRICKS_HOST`, `DATABRICKS_CLIENT_ID` and `DATABRICKS_CLIENT_SECRET`
repository secrets. GitHub runs the schedule only from the default branch.

## Thesis inputs

`--only thesis_construction` makes sure the thesis table's inputs are on disk:
`db1b` 2021Q4 to 2023Q4, `t100_mark` 2021 to 2023, `gdp` and `jet_fuel`. It has
no data folder of its own; each input goes to that source's folder, and saved
periods are skipped.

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
- Ingest again after every edit. Reading the distances fails if the CSV has
  changed since it was ingested.
- Without the CSV, such as after a restore from the volume, the distances are
  read from the Parquet, which must match the SHA-256 in its manifest.
- A rejected CSV leaves the previous Parquet and manifest as they were.
- When the CSV is absent, `ingest` keeps the saved Parquet. With no saved
  Parquet, on disk or in the volume, it reports a failure for `custom`.

## Storage rules

These cover the files under `data/raw/`; `on_time` has them only with
`--local-only`.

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
  `airports`, the old file stays until the new one is ready. If the volume has a
  copy, the next run without `--force` restores it.
