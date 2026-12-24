# Airline Route Exit Research

Python pipelines for studying U.S. airline route exits with Bureau of
Transportation Statistics (BTS) On-Time, T-100, and DB1B data. The repository
builds monthly route-exit reports, a quarterly ULCC exit panel, an airline
business-model spectrum, and a combined flight panel.

## Quick start

Run commands from the repository root. Python 3.13.16 and `uv` are required.

```bash
uv python install 3.13.16
uv sync --locked --python 3.13.16 --all-groups
uv run ruff check
uv run ruff format --check
uv run ty check
```

Source records and generated results are local: `data/`, `planning/`,
`outputs/`, and `output/` are ignored by Git. Commands write their reports to
`outputs/` by default; nothing writes to `output/` by default, which only holds
files from earlier runs. The hand-maintained airport-to-city distances
used by spectrum scoring belong in `data/raw/custom/airport_cbd_distances.csv`.
They are not downloaded automatically. Keep a separate copy of local data and
research outputs before moving machines.

## Main workflows

| Task | Command | Main output |
| --- | --- | --- |
| Gather registered BTS sources | `uv run python -c "from airline_research.ingestion.run_all import run_all; run_all()"` | Validated Parquet under `data/raw/` |
| Clean the raw data | `uv run python -m airline_research.cleaning.run_all` | Tables under `data/cleaned/` |
| Run all models | `uv run python -m airline_research.models.run_all` | Tables under `data/models/` |
| Quarterly ULCC exits | `uv run python expand_ulcc_dataset.py` | Market-quarter panel under `data/models/ulcc/` |
| Match ULCC controls | `uv run python match_ulcc_controls.py` | Matched pairs and stacked panel under `data/models/ulcc/` |
| ULCC robustness checks | `uv run python run_ulcc_robustness_checks.py --checks event-study parallel-trends --outcomes log_average_fare` | Event coefficients and joint leads under `data/models/ulcc/robustness_checks/`; figures under `outputs/ulcc/robustness_checks/` |
| Run all robustness checks | `uv run python -m airline_research.robustness.run_all` | Tables and `run_manifest.json` under `data/models/ulcc/robustness_checks/`; figures under `outputs/ulcc/robustness_checks/` |
| Monthly carrier route exits | `uv run python identify_airline_route_exits.py` | Text and Excel reports under `outputs/`; events under `data/models/route_exits/` |
| Business-model inputs | `uv run python collect_airline_business_model_data.py --start-year 2021 --end-year 2025 --datasets on_time p12 p6 p10 b43` | Local BTS inputs |
| Business-model scores | `uv run python score_airline_business_models.py` | `business_model_spectrum.xlsx` and `diagnostics.json` under `outputs/business_model_spectrum/` |
| Combined flight panel | `uv run python -m airline_research.dataset_builder.final_pipeline` | `outputs/initial_flights.xlsx`; diagnostics under `outputs/dataset_builder/` |
| Airport locations | `uv run python build_airport_locations.py` | `outputs/airport_locations.xlsx` and `outputs/airport_locations_diagnostics.json` |

Run cleaning first: the model, monthly exit, scoring, and ULCC commands read the
cleaned tables under `data/cleaned/` and do not download data. To run every
model, or one of them:

```bash
uv run python -m airline_research.cleaning.run_all
uv run python -m airline_research.models.run_all
uv run python -m airline_research.models.run_all --only route_exits
```

`--only NAME` takes `route_exits`, `business_model`, `ulcc_exits`,
`ulcc_matching`, `ulcc_followup`, or `ulcc_thesis_adaptation`; a single run uses
what earlier runs left on disk. In a full run, a failed model skips the ones that
read its output.

To run every robustness check, or one of them, after the models have run:

```bash
uv run python -m airline_research.robustness.run_all
uv run python -m airline_research.robustness.run_all --only event-study
```

`--only NAME` takes `parallel-trends`, `event-study`, `spillover`, `drop-event`,
or `specification-stability`. A failed check does not stop the others; the
command then exits non-zero. A failed check keeps its earlier files, and
`run_manifest.json` describes only the latest run and names the failed checks.
`run_ulcc_robustness_checks.py` behaves the same way.

Use `--help` on any of these commands for paths, thresholds, and other options.
See [GATHERING_STORAGE_INVARIANTS.md](docs/GATHERING_STORAGE_INVARIANTS.md)
for storage and recovery rules.

## Redrawing reports

The report run_all rebuilds reports under `outputs/` from saved tables, without
running a model. Clean the data and run the models first; the figures also need
the ULCC robustness checks to have been run.

```bash
uv run python -m airline_research.visualizations.run_all
uv run python -m airline_research.visualizations.run_all --only scoring
```

| `--only NAME` | Reads | Writes under `outputs/` |
| --- | --- | --- |
| `route_exits` | Saved exit events and their run settings | `airline_route_exits.txt` and `route_exit_summary_tables.xlsx`; operator-level names end in `_operating` |
| `scoring` | Cleaned carrier-year measures and saved score tables | `business_model_spectrum/business_model_spectrum.xlsx` |
| `robustness_figures` | Saved robustness check tables | PNG files under `ulcc/robustness_checks/` |

A figure table that was never saved is listed as skipped. A report that cannot
be built, such as one with a missing input table, does not stop the others, and
the command then exits with an error.

## Quarterly ULCC study

The default quarterly design studies Frontier (`F9`), Spirit (`NK`), and
Allegiant (`G4`) exits from undirected airport pairs. A candidate carrier was
active in each of four preceding quarters with at least 12 departures; it is
absent in the exit quarter and four following quarters while another carrier
continues serving the market. T-100 operating outcomes extend through 2025Q4
in the full-period analysis; DB1B fare coverage ends at 2025Q2.

The ULCC commands read the cleaned ulcc tables and do not download data. Create
those tables first, then build the panel:

```bash
uv run python -m airline_research.cleaning.run_all --only ulcc
uv run python expand_ulcc_dataset.py \
  --start-quarter 2021Q1 --end-quarter 2025Q4
```

Matching, robustness checks, follow-up, and thesis adaptation each read the
tables written by earlier stages. All result tables are Parquet (with JSON
diagnostics) in fixed folders under `data/models/ulcc/`; the robustness check
figures are PNG files under `outputs/ulcc/robustness_checks/`. A rerun replaces
the files it writes, so copy results aside to keep them. Matching uses
the prospective control design by default: it selects with only pre-exit
information, and the follow-up censors a control when its matched ULCC later
becomes inactive. The historical match (`--no-prospective-controls`) requires the
control ULCC to remain active after the treated exit, so its future-service
eligibility is a limitation. **Neither the primary benchmark nor a
non-rejected lead test establishes causal identification.**

The full-period 87-exit comparison, event-time coverage, thesis adaptation,
limitations, and reproduction commands are in
[ULCC_CONTROL_DESIGN_REVIEW.md](docs/ULCC_CONTROL_DESIGN_REVIEW.md). The historical
Phase 6 results are archived locally under `planning/phase6/validation/`;
older files in `output/` are not the full-period baseline.

To run the thesis checks on the selected sample, build the prospective risk set
and the follow-up controls after the panel, then run the adaptation. The last
command does not run matching; it reads what the earlier stages last wrote:

```bash
uv run python match_ulcc_controls.py --prospective-controls
uv run python -m airline_research.ulcc.control_followup.cli
uv run python -m airline_research.ulcc.thesis_adaptation.cli
```

It stops if the follow-up tables do not hold the 87 exits and 741 fare cells the
thesis checks fix. Results go to `data/models/ulcc/thesis_adaptation/`.

## Other research pipelines

The monthly exit command identifies nonstop airport-pair service gaps for a
marketing carrier by default. It reads the cleaned route_exits tables and can
switch to physical operators:

```bash
uv run python -m airline_research.cleaning.run_all --only route_exits
uv run python identify_airline_route_exits.py
uv run python identify_airline_route_exits.py --carrier-level operator
```

The business-model scorer uses six indices from 20 product and organizational
measures. It reads the cleaned carrier-year measures, which need the local
airport-to-city distances noted above. Cleaning writes the list of airports to
fill in to
`data/cleaned/business_model/airport_cbd_distance_template.parquet`. After
editing the distances, convert the CSV and clean again before scoring:

```bash
uv run python -c "from airline_research.ingestion.run_all import run_all; run_all('custom')"
uv run python -m airline_research.cleaning.run_all --only business_model
uv run python score_airline_business_models.py
```

Use `--strict` to require complete coverage for each score.

The combined flight panel links On-Time, T-100, DB1B, monthly exits, and
business-model categories. Its monthly exits come from the cleaned route_exits
tables, so clean first. Its input attribution and fare rules are in
[DATASET_BUILDER_METHODOLOGY.md](docs/DATASET_BUILDER_METHODOLOGY.md).

The top-level scripts are stable entry points; implementation lives under
`src/airline_research/`. `uv.lock` is the dependency lockfile. The original thesis is in
`papers/Evan_Cille_Thesis_Final.pdf`.
