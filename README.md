# Airline Route Exit Research

Python pipelines for studying U.S. airline route exits with Bureau of
Transportation Statistics (BTS) On-Time, T-100, and DB1B data. The repository
builds monthly route-exit reports, a quarterly ULCC exit panel, an airline
business-model spectrum, and a combined flight panel.

## Quick start

Run commands from the repository root. Python 3.11.5 and `uv` are required.

```bash
uv python install 3.11.5
uv sync --locked --python 3.11.5 --all-groups
uv run ruff check
uv run ruff format --check
uv run ty check
uv run pytest
uv run python verify_migration_interfaces.py
```

Source records and generated results are local: `data/`, `planning/`, and
`output/` are ignored by Git. The hand-maintained airport-to-city distances
used by spectrum scoring belong in `data/manual/airport_cbd_distances.csv`.
They are not downloaded automatically. Keep a separate copy of local data and
research outputs before moving machines.

## Main workflows

| Task | Command | Main output |
| --- | --- | --- |
| Gather registered BTS sources | `uv run python gather_data.py` | Validated Parquet under `data/parquet/` |
| Quarterly ULCC exits | `uv run python expand_ulcc_dataset.py` | Market-quarter panel under `output/expanded_dataset/` |
| Match ULCC controls | `uv run python match_ulcc_controls.py` | Matched pairs and stacked panel |
| ULCC robustness checks | `uv run python run_ulcc_robustness_checks.py --checks event-study parallel-trends --outcomes log_average_fare` | Event coefficients and joint leads |
| Monthly carrier route exits | `uv run python identify_airline_route_exits.py` | Text and Excel reports under `output/` |
| Business-model inputs | `uv run python collect_airline_business_model_data.py --start-year 2021 --end-year 2025 --datasets on_time p12 p6 p10 b43` | Local BTS inputs |
| Business-model scores | `uv run python score_airline_business_models.py --start-year 2021 --end-year 2025 --carriers AA AS B6 DL F9 G4 HA NK OO UA WN` | Scores under `output/business_model_spectrum/` |
| Combined flight panel | `uv run python -m airline_research.dataset_builder.final_pipeline` | `output/initial_flights.xlsx` and diagnostics |
| Airport locations | `uv run python build_airport_locations.py` | `output/airport_locations.csv` |

Use `--help` on any command for input paths, dates, thresholds, and other
options. Commands use local validated Parquet when present and can gather
missing official BTS files when their download options are enabled.
`gather_data.py --storage-report --verify` audits retained sources;
`gather_data.py --maintain` previews cache maintenance without changing source
generations. See [GATHERING_STORAGE_INVARIANTS.md](GATHERING_STORAGE_INVARIANTS.md)
for storage and recovery rules.

## Quarterly ULCC study

The default quarterly design studies Frontier (`F9`), Spirit (`NK`), and
Allegiant (`G4`) exits from undirected airport pairs. A candidate carrier was
active in each of four preceding quarters with at least 12 departures; it is
absent in the exit quarter and four following quarters while another carrier
continues serving the market. T-100 operating outcomes extend through 2025Q4
in the full-period analysis; DB1B fare coverage ends at 2025Q2.

Build a panel from existing local sources:

```bash
uv run python expand_ulcc_dataset.py \
  --start-quarter 2021Q1 --end-quarter 2025Q2
```

Add `--download` to obtain missing BTS sources. The historical default control
match requires the control ULCC to remain active after the treated exit, so its
future-service eligibility is a limitation. The prospective control design
uses only pre-exit information for selection and censors a control when its
matched ULCC later becomes inactive. **Neither the primary benchmark nor a
non-rejected lead test establishes causal identification.**

The full-period 87-exit comparison, event-time coverage, thesis adaptation,
limitations, and exact reproduction commands are in
[ULCC_CONTROL_DESIGN_REVIEW.md](ULCC_CONTROL_DESIGN_REVIEW.md). The historical
Phase 6 results are archived locally under `planning/phase6/validation/`;
older files in `output/` are not the full-period baseline.

To run the fixed selected-sample thesis checks without rematching routes:

```bash
uv run python -m airline_research.ulcc.thesis_adaptation.cli \
  --input-dir planning/phase6/validation/ulcc_full/baseline_exports/default \
  --followup-dir output/expanded_dataset/control_design_followup/final_sequential_main \
  --risk-set-dir output/expanded_dataset/control_design_review/prospective_1 \
  --output-dir output/expanded_dataset/thesis_adaptation/new_run
```

Choose a new output directory for each analysis run; the CLI does not overwrite
an existing result directory.

## Other research pipelines

The monthly exit command identifies nonstop airport-pair service gaps for a
marketing carrier by default. It can gather missing On-Time records or switch
to physical operators:

```bash
uv run python identify_airline_route_exits.py --download-marketing-data
uv run python identify_airline_route_exits.py --carrier-level operator
```

The business-model scorer uses six indices from 20 product and organizational
measures. It needs the local airport-to-city distances noted above; the first
run writes a template under `output/business_model_spectrum/` if they are
missing. Use `--strict` to require complete coverage for each score.

The combined flight panel links On-Time, T-100, DB1B, monthly exits, and
business-model categories. Its input attribution and fare rules are in
[DATASET_BUILDER_METHODOLOGY.md](DATASET_BUILDER_METHODOLOGY.md).

The top-level scripts are stable entry points; implementation lives under
`src/airline_research/`. `uv.lock` is the dependency lockfile, and
`requirements.txt` is a compatibility export. The original thesis is in
`Papers/Evan_Cille_Thesis_Final.pdf`.
