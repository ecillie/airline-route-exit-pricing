# Airline Route Exit Research

Python pipelines for studying U.S. airline route exits with Bureau of
Transportation Statistics (BTS) On-Time, T-100 and DB1B data: monthly route
exits, a quarterly ULCC exit study and an airline business-model spectrum.

## Quick start

Run commands from the repository root. You need `uv`.

```bash
uv python install 3.13.16
uv sync --locked --python 3.13.16 --all-groups
```

A fresh clone has no `data/` folder. Copy your hand-maintained airport-to-city
distances into it
([format](src/airline_research/ingestion/README.md#airport-to-city-distances)):

```bash
mkdir -p data/raw/custom
cp /path/to/your-distances.csv data/raw/custom/airport_cbd_distances.csv
```

`ingest` saves the data in the Databricks volume `workspace.raw.bts`. Cleaning
copies every source it needs from that volume into a temporary folder, so log in
first. Both use your default profile, or the one in `DATABRICKS_CONFIG_PROFILE`:

```bash
databricks auth login
```

Then download the data and run the pipeline:

```bash
uv run airline-research ingest
uv run airline-research all
```

To work without Databricks, add `--local-only` to `ingest`, `clean`, `all` or
`thesis`. `ingest` then keeps every source under `data/raw/` and saves nothing in
the volume. `clean` and `all` read every source from `data/raw/`. In Python, the
cleaners can also [read every source from a folder you
give](src/airline_research/cleaning/README.md#raw-data).

- `all` runs `clean`, `model`, `robustness` and `visualize`. It does not run
  `ingest`, and it stops at the first stage that fails.
- The thesis rebuild runs, downloads included, with
  `uv run airline-research thesis`. See [the run guide](docs/thesis-construction.md).
- `ingest` and `thesis` check the login before any download.
- Without the CSV, `ingest` needs the distances already in the volume. A Parquet
  file on disk counts only with `--local-only`. With no saved distances, it
  reports a failure for `custom` and exits with an error. The other sources still
  download. `business_model` cleaning from the volume then fails until the
  [distances](src/airline_research/cleaning/README.md#cbd-distances) are
  published.
- The `ulcc_thesis_adaptation` model stops unless its inputs hold 87 exits and
  741 fare cells. If `all` stops there, run `uv run airline-research robustness`
  and then `uv run airline-research visualize`.

The restructured pipeline has not been verified on real data.

Check the code with:

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
uv run ty check
```

## Logs

Each command logs to the terminal and to
`.logs/airline-research-YYYY-MM-DD.log` under the project folder. Git ignores
`.logs/`. Set `AIRLINE_RESEARCH_LOG_DIR` to write the files to another folder.

The file holds one JSON object per line, for example:

```json
{"path": "/path/to/repo/data/cleaned/route_exits/events.parquet", "rows": 3, "columns": 2, "topic": "route_exits", "table": "events", "time": "2026-12-26T13:31:19.408-07:00", "level": "DEBUG", "service": "cleaning", "service_type": "route_exits", "msg": "wrote route_exits/events: 3 rows", "run_id": "56a3c5ded6df47129c7de95fe3dabb85", "logger": "airline_research.util.parquet_tables", "line": 53}
```

| Field | Holds |
| --- | --- |
| `time` | Local time with its UTC offset |
| `level` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `service` | The part of the pipeline, such as `ingestion` or `modelling`; may be null |
| `service_type` | The source, topic or check, such as `db1b` or `route_exits`; may be null |
| `msg` | The message |
| `run_id` | The same for every line from one run |
| `logger`, `line` | The module and line that logged it |

Some lines add fields of their own, such as `path` and `rows` for a written
table. An error logged with its traceback adds `error_type` and `traceback`.
A rejected command line, such as a misspelled stage or option, is filed as an
`ERROR` with argparse's message and the `arguments` it was given.

Terminal lines are plain text on stderr. Reports and progress messages go there
and to the log file; a command writes no report to stdout. Debug
messages are always in the file and show on the terminal only with `--debug`.

## Where to look

Add `--help` to any `uv run airline-research` stage for its options.

| For | Read |
| --- | --- |
| Downloads, sources and the distances CSV | [Ingestion](src/airline_research/ingestion/README.md) |
| Cleaned tables and their defaults | [Cleaning](src/airline_research/cleaning/README.md) |
| Models and exit rules | [Models](src/airline_research/models/README.md) |
| Robustness checks | [Robustness](src/airline_research/robustness/README.md) |
| Reports and figures | [Reports](src/airline_research/visualizations/README.md) |
| ULCC control designs and results | [Control designs](docs/ulcc-control-designs.md) |
| ULCC follow-up comparison | [Follow-up](docs/ulcc-followup.md) |
| ULCC checks on the thesis | [Thesis checks](docs/ulcc-thesis-checks.md) |
| Rerunning the ULCC designs | [Reproduction](docs/ulcc-reproduction.md) |
| Where cleaned tables and datasets are saved | [Saved tables](docs/saved-tables.md) |

## Repository map

| Path | Holds |
| --- | --- |
| `src/airline_research/` | Pipeline code and the `airline-research` command |
| `tests/` | Tests |
| `docs/` | Method and results documents |
| `papers/` | [The original thesis](papers/Evan_Cille_Thesis_Final.pdf) |
| `notebooks/` | Empty, for notebooks |
| `data/` | Raw, cleaned and model tables. Not in Git. |
| `outputs/` | Reports and figures. Not in Git. |

Keep your own copy of `data/` and `outputs/` before moving machines.
