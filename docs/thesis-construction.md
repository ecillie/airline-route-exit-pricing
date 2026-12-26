# Running the thesis rebuild

How to rebuild the [thesis](../papers/Evan_Cille_Thesis_Final.pdf) tables from
real downloads and compare them with the printed ones. Run every command from
the repository root, after the [quick start](../README.md#quick-start) setup.

No step here has been run on real data.

## Commands, in order

| Step | What it does |
| --- | --- |
| 1 | Download the four inputs |
| 2 | Build the route-carrier-quarter table |
| 3 | Fit the nine model columns and the summary statistics |
| 4 | Run the event study and the run without 2022Q4 |
| 5 | Draw the figures |
| 6 | Compare with the thesis |

```bash
uv run airline-research ingest --only thesis_construction
uv run airline-research clean --only thesis_construction
uv run airline-research model --only thesis_construction
uv run airline-research robustness --only thesis_construction
uv run airline-research visualize --only thesis_construction
uv run python -m airline_research.models.thesis_construction.compare
```

Each step reads what the earlier ones wrote. Plain `ingest`, `clean`, `model`,
`robustness`, `visualize` and `all` do not run the thesis topic.

## What each step reads and writes

| Step | Writes |
| --- | --- |
| 1 | `data/raw/db1b/` (2021Q4 to 2023Q4), `data/raw/t100_mark/` (2021 to 2023), `data/raw/gdp/` and `data/raw/jet_fuel/` |
| 2 | `data/cleaned/thesis_construction/`: `route_carrier_quarters` and `passengers_by_quarter` |
| 3 | `data/models/thesis_construction/`: `model_columns` and `summary_statistics`; LaTeX in `outputs/thesis_construction/` |
| 4 | `data/models/thesis_construction/`: `event_study` and `model_columns_without_2022q4`; LaTeX in `outputs/thesis_construction/` |
| 5 | PNG files in `outputs/thesis_construction/` |
| 6 | `outputs/thesis_construction/comparison.md` |

## Downloads

- The downloads come from BTS and the St. Louis Fed, so they need a network.
  DB1B files are large.
- Periods already on disk are skipped. A failed input is named in the error;
  run the command again to fetch what is missing. See
  [ingestion](../src/airline_research/ingestion/README.md#thesis-inputs).
- If BTS refuses the T-100 Market download, keep the error message. Do not put
  a hand-edited file in its place.

## Reading the comparison

The report lists every printed cell of Tables 3.1, 5.1, 5.2 and 5.3 with the new
value beside it.

| Mark | Meaning |
| --- | --- |
| `same` | The new value rounds to the printed one, with the same stars |
| `DIFFERS` | It does not |
| `missing` | There is no new value; the step that makes it has not run or did not save it |
| `not identified` | GDP growth or jet fuel price: the quarter effects absorb them, so the value is arbitrary |
| `not shown in thesis` | The passenger capacity row, which the printed Table 5.1 leaves out |

It also says whether any Albany-Syracuse row is in the sample, and sets the
observation counts for all rows, treatment and control beside 182, 78 and 104.

BTS revises its files and the original downloads are gone, so some cells may
differ. Do not change a filter or a definition to bring a number closer without
deciding that as a change to the method.
