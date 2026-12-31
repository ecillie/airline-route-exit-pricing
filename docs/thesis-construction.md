# Running the thesis rebuild

How to rebuild the [thesis](../papers/Evan_Cille_Thesis_Final.pdf) tables from
real downloads. Run every command from
the repository root, after the [quick start](../README.md#quick-start) setup.

## One command

```bash
uv run airline-research thesis
```

It runs the five steps below in order and stops at the first failure.

## Commands, in order

| Step | What it does |
| --- | --- |
| 1 | Download the four inputs |
| 2 | Build the route-carrier-quarter table |
| 3 | Fit the nine model columns and the summary statistics |
| 4 | Run the event study and the run without 2022Q4 |
| 5 | Draw the figures |

```bash
uv run airline-research ingest --only thesis_construction
uv run airline-research clean --only thesis_construction
uv run airline-research model --only thesis_construction
uv run airline-research robustness --only thesis_construction
uv run airline-research visualize --only thesis_construction
```

Each step reads what the earlier ones wrote. Plain `ingest`, `clean`, `model`,
`robustness`, `visualize` and `all` do not run the thesis topic.

## What each step reads and writes

| Step | Writes |
| --- | --- |
| 1 | `db1b` (2021Q4 to 2023Q4), `t100_mark` (2021 to 2023), `gdp` and `jet_fuel`, saved in the Databricks volume; with `--local-only`, in those folders under `data/raw/` |
| 2 | `data/cleaned/thesis_construction/`: `route_carrier_quarters` and `passengers_by_quarter` |
| 3 | `data/models/thesis_construction/`: `model_columns` and `summary_statistics`; LaTeX in `outputs/thesis_construction/` |
| 4 | `data/models/thesis_construction/`: `event_study` and `model_columns_without_2022q4`; LaTeX in `outputs/thesis_construction/` |
| 5 | PNG files in `outputs/thesis_construction/` |

Step 2 copies its four sources from the Databricks volume into a temporary
folder and reads them there. When `clean` or `thesis` is given `--local-only`,
it reads them from `data/raw/` instead.

## Downloads

- The downloads come from BTS and the St. Louis Fed, so they need a network.
  DB1B files are large.
- Periods already saved are skipped. A failed input is named in the error;
  run the command again to fetch what is missing. See
  [ingestion](../src/airline_research/ingestion/README.md#thesis-inputs).
- If BTS refuses the T-100 Market download, keep the error message. Do not put
  a hand-edited file in its place.

BTS revises its files and the original downloads are gone, so some results may
differ from the printed thesis. Do not change a filter or a definition to bring a
number closer without deciding that as a change to the method.
