# Airline Route Exit Research

Python pipelines for studying U.S. airline route exits with Bureau of
Transportation Statistics (BTS) On-Time, T-100 and DB1B data: monthly route
exits, a quarterly ULCC exit study, an airline business-model spectrum and a
combined flight panel.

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

Then download the BTS data and run the pipeline:

```bash
uv run airline-research ingest
uv run airline-research all
```

- `all` runs `clean`, `model`, `robustness` and `visualize`. It does not
  download, and it stops at the first stage that fails.
- The thesis rebuild runs, downloads included, with
  `uv run airline-research thesis`. See [the run guide](docs/thesis-construction.md).
- The combined flight panel (`flight_panel`) is built only when named:
  `uv run airline-research model --only flight_panel`.
- Without the CSV, `ingest` reports a failure for `custom` and exits with an
  error. The other sources still download, and distance measures stay blank.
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

## Where to look

Add `--help` to any `uv run airline-research` stage for its options.

| For | Read |
| --- | --- |
| Downloads, sources and the distances CSV | [Ingestion](src/airline_research/ingestion/README.md) |
| Cleaned tables and their defaults | [Cleaning](src/airline_research/cleaning/README.md) |
| Models and exit rules | [Models](src/airline_research/models/README.md) |
| Robustness checks | [Robustness](src/airline_research/robustness/README.md) |
| Reports and figures | [Reports](src/airline_research/visualizations/README.md) |
| Combined flight panel | [Flight panel methodology](docs/dataset-builder-methodology.md) |
| ULCC control designs and results | [Control designs](docs/ulcc-control-designs.md) |
| ULCC follow-up comparison | [Follow-up](docs/ulcc-followup.md) |
| ULCC checks on the thesis | [Thesis checks](docs/ulcc-thesis-checks.md) |
| Rerunning the ULCC designs | [Reproduction](docs/ulcc-reproduction.md) |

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
