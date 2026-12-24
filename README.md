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

Source records and generated results are local: `data/`, `planning/`, and
`output/` are ignored by Git. The hand-maintained airport-to-city distances
used by spectrum scoring belong in `data/manual/airport_cbd_distances.csv`.
They are not downloaded automatically. Keep a separate copy of local data and
research outputs before moving machines.

## Main workflows

| Task | Command | Main output |
| --- | --- | --- |
| Gather registered BTS sources | `uv run python gather_data.py` | Validated Parquet under `data/parquet/` |
| Quarterly ULCC exits | `uv run python expand_ulcc_dataset.py` | Market-quarter panel under `data/models/ulcc/` |
| Match ULCC controls | `uv run python match_ulcc_controls.py` | Matched pairs and stacked panel under `data/models/ulcc/` |
| ULCC robustness checks | `uv run python run_ulcc_robustness_checks.py --checks event-study parallel-trends --outcomes log_average_fare` | Event coefficients and joint leads under `data/models/ulcc/robustness_checks/` |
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
generations. See [GATHERING_STORAGE_INVARIANTS.md](docs/GATHERING_STORAGE_INVARIANTS.md)
for storage and recovery rules.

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
tables written by earlier stages. All results are Parquet tables (with JSON
diagnostics and PNG plots) in fixed folders under `data/models/ulcc/`. A rerun
replaces the files it writes, so copy results aside to keep them. The historical
default control
match requires the control ULCC to remain active after the treated exit, so its
future-service eligibility is a limitation. The prospective control design
uses only pre-exit information for selection and censors a control when its
matched ULCC later becomes inactive. **Neither the primary benchmark nor a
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
uv run python match_ulcc_controls.py --prospective-controls \
  --disable-global-balance --allow-unlimited-control-reuse
uv run python -m airline_research.ulcc.control_followup.cli
uv run python -m airline_research.ulcc.thesis_adaptation.cli
```

It stops if the follow-up tables do not hold the 87 exits and 741 fare cells the
thesis checks fix. Results go to `data/models/ulcc/thesis_adaptation/`.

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
[DATASET_BUILDER_METHODOLOGY.md](docs/DATASET_BUILDER_METHODOLOGY.md).

The top-level scripts are stable entry points; implementation lives under
`src/airline_research/`. `uv.lock` is the dependency lockfile. The original thesis is in
`papers/Evan_Cille_Thesis_Final.pdf`.
