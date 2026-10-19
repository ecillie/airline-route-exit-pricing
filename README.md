# Airline Route Exit Research

This project builds research datasets from U.S. Bureau of Transportation
Statistics (BTS) data. It contains four related pipelines:

1. `expand_ulcc_dataset.py` creates a quarterly panel around ultra-low-cost
   carrier (ULCC) exits for staggered difference-in-differences analysis.
2. `identify_airline_route_exits.py` identifies monthly nonstop route exits by
   any marketing or operating carrier and creates readable summary reports.
3. `collect_airline_business_model_data.py` and
   `score_airline_business_models.py` recreate the six-index airline
   business-model spectrum developed by Lohmann and Koo (2013).
4. `airline_research.dataset_builder.final_pipeline` combines quarterly On-Time, T-100,
   DB1B, route-exit, and business-model data into a research-ready flight
   panel with merge diagnostics.

The commands are lightweight entry points. Their implementations live under
`src`, with separate files for data loading, analysis, downloads,
configuration, scoring, and reporting.

## Parquet-first data gathering

The existing commands now look for source records under `data/parquet` first.
If the relevant Parquet is missing, they import a legacy ZIP when one is present;
otherwise they download the official BTS source, validate it, save it as Parquet,
and remove the temporary download. The hand-maintained
`data/manual/airport_cbd_distances.csv` remains separate.

Parquet contains every source record and field, rather than only analytical
summaries. Source fields retain their original text so identifiers, leading zeros
and decimal spellings survive. The readers create typed Parquet projections on
first use, preserving the original pandas inference and batch sizes. Later reads
of a retained projection require no ZIP opens, CSV parsing or network access. A new
column selection or batch size can be prepared locally from the source Parquet.

Compatible calculations also reuse exact per-source summaries for monthly
marketing service, combined-panel inputs, ULCC operations/fares, spectrum
fares/punctuality, and airport evidence. These retain the original chunk
boundaries, types, order, and arithmetic. Different consumers keep their own
definitions; the two On-Time collections remain separate. Source revisions,
relevant settings, implementation changes, and dependency versions invalidate
summaries. Each run still discovers its inputs, applies final thresholds and
coverage rules, performs downstream analysis, and writes its usual exports.
Custom inputs and summaries that cannot round-trip exactly use the original
computation.

The existing `data/raw/...` arguments remain logical source locations and period
identifiers; their ZIP files need not exist. They map to versioned Parquet files
and manifests under `data/parquet/data/...`. Each manifest records source hashes,
member names, columns, record counts and validation. Data caches remain local and
are excluded from Git by the existing `data/` ignore rule.

To gather all currently registered periods explicitly, or just one source:

```bash
uv run python gather_data.py
uv run python gather_data.py data/raw/db1b/DB1BMarket_2021Q1.zip
```

The installed package exposes the same command as
`python -m airline_research.gathering.cli`; `gather_data.py` remains the
checkout entry point.

Ordinary analysis commands gather automatically when necessary. `gather_data.py
--force` explicitly refreshes the selected sources from BTS. Failed downloads or
conversions leave the last published generation intact. Gathering checks for a
5 GiB free-space reserve. Original CSV/ZIP inputs outside the managed repository
source locations remain supported.

Reader views and analytical summaries share a **256 MiB persistent budget**, including their manifests,
across all source generations. Compact summaries have retention priority, with
LRU eviction within each class. Active iterators pin their views. A view that cannot fit
is read from temporary storage and removed when its iterator closes; calculations
and batch boundaries are preserved. Full source generations have no expiry and
are never removed by reader-cache controls.
New typed projections used only while producing a summary are served from
temporary storage; existing typed hits remain available.
This leaves persistent capacity for summaries and for typed inputs needed by
consumers without summaries. Active-reader locks still protect every open view.
Summaries that cannot fit are calculated without persistent reuse. The storage
report lists summary bytes as a subset of reader-view bytes; the same maintenance
commands clear both kinds of rebuildable data.

Storage controls are optional; existing analysis commands need no new flags:

```bash
uv run python gather_data.py --storage-report --verify
uv run python gather_data.py --maintain
uv run python gather_data.py --maintain --view-budget-mib 256 --apply
uv run python gather_data.py --maintain --clear-views --apply
uv run python gather_data.py data/raw/db1b/DB1BMarket_2021Q1.zip --recover generation_<id>
```

`--maintain` defaults to a dry run. Applying it also removes abandoned build and
download staging after active readers/builders finish. Budget changes persist;
zero disables persistent reader views. Maintenance never prunes source
generations, manual data, exports, or benchmark references. Close partially
consumed chunk iterators to release their pins and temporary files.

`--storage-report --verify` checks source hashes offline and lists retained
generation names. Recovery validates every source file before atomically
selecting the specified compatible generation; selecting an older revision is
explicit. A supplied local ZIP must agree with the selected recovery revision.
Failed recovery leaves the pointer intact. Incomplete source generations are
retained for inspection and never silently substituted for the selected revision.

Reports separate source records, reader views, metadata, temporary files,
benchmarks, exports, and manual inputs. Builds are serialized for disk preflight,
reserve space for expanded data, and record temporary peaks in operational
metadata. Downloads check free space before writing each chunk. Warm compatible
readers remain concurrent. Dependency or reader-code changes create fresh view
keys while preserving original source records.
The storage and exact-reuse guarantees are detailed in
[GATHERING_STORAGE_INVARIANTS.md](GATHERING_STORAGE_INVARIANTS.md).

## Airline business-model spectrum

This pipeline translates 20 airline product and organizational measures into
six indices (revenue, connectivity, convenience, comfort, aircraft, and labor)
and an overall score. As in the paper, zero is the LCC end of the spectrum and
one is the full-service-network-carrier (FSNC) end.

The scorer uses the paper's legacy Excel `PERCENTRANK` method across all
carrier-year observations for each measure. Measures where a larger value is
LCC-like (for example, fleet uniformity and aircraft utilization) are reversed.
For an observed value, the legacy function uses the first matching position in
the sorted sample divided by `n - 1`; ties therefore affect the score.
Measures are averaged within each index, and the six indices receive equal
weight in the overall score.

Punctuality is attributed to the operating carrier by default, consistent with
the T-100 carrier basis. Use `--on-time-carrier-basis marketing` when the
research design instead calls for brand-level attribution.

### Collect the missing public inputs

The source inventory includes T-100, DB1B, marketing-carrier and business-model
files. The limited marketing files do not contain the delay fields required for
the convenience index. To download complete on-time files plus the Form 41
financial, employee, and fleet schedules for 2021-2025:

```bash
uv run python collect_airline_business_model_data.py \
  --start-year 2021 \
  --end-year 2025 \
  --datasets on_time p12 p6 p10 b43
```

Add `t100` or `db1b` to `--datasets` when those inputs are missing. DB1B files
are very large; download only the years needed for the scoring window.
Existing Parquet is reused; missing sources are downloaded and converted.

### Build and score the carrier panel

```bash
uv run python score_airline_business_models.py \
  --start-year 2021 \
  --end-year 2025 \
  --carriers AA AS B6 DL F9 G4 HA NK OO UA WN
```

The first run writes
`output/business_model_spectrum/airport_cbd_distance_template.csv`. Enter the
airport-to-CBD distances in its `distance_to_cbd_miles` column, save the result
as `data/manual/airport_cbd_distances.csv`, and rerun the scorer. This manual
step mirrors the source paper, which obtained this measure outside BTS.

Use `--strict` when the overall score should be blank unless every one of the
20 measures is available. Without `--strict`, coverage-aware partial scores are
retained and explicitly labeled `partial_*`.

The main outputs are:

- `carrier_year_raw_metrics.csv` - the auditable inputs to normalization;
- `carrier_year_metric_scores.csv` - every raw value and percentile rank;
- `carrier_year_index_scores.csv` - annual six-index scores and coverage;
- `carrier_spectrum_scores.csv` - carrier averages over the selected years;
- `spectrum_summary.csv` - compact final ranking;
- `metric_coverage.csv`, `metric_definitions.csv`, and `diagnostics.json` -
  methodology and completeness checks.

See `BUSINESS_MODEL_SPECTRUM.md` for the full source-to-measure mapping and
important comparability notes.

## Setup

The locked baseline uses Python 3.11.5. Install it with `uv`, then sync the
project from the lockfile:

```bash
uv python install 3.11.5
uv sync --locked --python 3.11.5 --all-groups
```

Run the commands below from the project directory. `uv run python` uses the
project environment. `pyproject.toml` and `uv.lock` are the dependency source of
truth; `requirements.txt` is a generated compatibility export. Source Parquet and
typed reader caches are stored under `data/parquet`; generated results are written
under `output`.

The GitHub Actions workflow is configured to run these checks. The public
interface check uses snapshots under `tests/contracts` and does not need the
archived `planning/` directory:

```bash
uv run ruff check
uv run ruff format --check
uv run ty check
uv run pytest
uv run python verify_migration_interfaces.py
```

## Research-ready quarterly flight panel

The final dataset builder uses Marketing Carrier On-Time records as its
route-quarter-carrier observation universe and merges in T-100 operating
outcomes, DB1B nonstop fares, monthly route-exit events, and airline
business-model categories.

The attribution, fare, source-coverage, and schema rules are recorded in
[the dataset-builder methodology](DATASET_BUILDER_METHODOLOGY.md).

Run the complete local build from the project directory:

```bash
uv run python -u -m airline_research.dataset_builder.final_pipeline
```

For an installed package, no-argument module commands use the current working
directory as the project root. To use data elsewhere, provide explicit paths:

```bash
uv run python -m airline_research.dataset_builder.final_pipeline \
  --raw-data-dir /research/data/raw \
  --score-path /research/output/business_model_spectrum/spectrum_summary.csv \
  --output-path /research/output/initial_flights.xlsx \
  --diagnostics-dir /research/output/dataset_builder
```

The separate `flights_pipeline` and `identify_exits` module commands also
accept `--raw-data-dir` and `--output-path`; exit matching additionally accepts
`--input-path`. Run any of these modules with `--help` to inspect its options.

The build reuses local Parquet and downloads a source if its cache is missing. It
uses complete monthly Marketing Carrier On-Time records for 2021-2025, annual
T-100 files for 2021-2025, DB1B Market files through 2025 Q2, and the business
model output at `output/business_model_spectrum/spectrum_summary.csv`.

### Aligning the carrier definitions

On-Time and DB1B identify the marketing or ticketing airline, while T-100
identifies the physical operator. This distinction matters for regional
affiliates operated on behalf of American, Alaska, Delta, and United. The
builder creates an exact route-quarter operator-to-marketing-carrier crosswalk
from On-Time records before merging T-100.

If an operator serves more than one marketing carrier on the same route in a
quarter, T-100 totals are allocated using performed-flight shares. Scheduled
shares are used only when all corresponding flights were cancelled. The final
columns `t100_direct_departures`, `t100_crosswalk_departures`,
`t100_unmapped_departures`, `t100_source_rows`, and
`t100_attribution_method` preserve the attribution provenance.

DB1B is restricted to one-coupon markets so its fares describe the same
nonstop airport pairs as T-100 and On-Time. `avg_fare` is weighted by DB1B
passengers. The indicators `t100_matched`, `db1b_matched`, and
`db1b_in_coverage` distinguish true merge gaps from structurally unavailable
fare data after 2025 Q2.

### Outputs and diagnostics

The primary workbook is `output/initial_flights.xlsx`. It contains 2021 Q1
through 2025 Q4 observations and is written through a temporary file so an
interrupted build does not replace a valid workbook.

Audit files are written under `output/dataset_builder`:

- `diagnostics.json` summarizes row counts, uniqueness, source-match rates,
  carrier coverage, affected events, and T-100 attribution methods.
- `merge_coverage_by_carrier.csv` and `merge_coverage_by_quarter.csv` report
  source coverage at useful review levels.
- `affected_observations.csv` contains every observed flight-panel row labeled
  as affected by an exit.
- `affected_event_summary.csv` provides one compact row per matched exit event.

The `affected` indicator begins in the exit quarter and ends before the return
quarter. The final dataset is an observed-service panel, not a balanced
carrier-route panel: an exiting carrier normally has no rows after service
ceases. Consequently, affected observations generally represent the partial
exit quarter and do not create synthetic zero-service observations during the
subsequent absence. Use the balanced panel produced by
`expand_ulcc_dataset.py` for event-time difference-in-differences analysis.

Carrier types are merged from the spectrum output. Complete LCC-side scores
map to `lcc`, complete FSNC-side scores map to `legacy`, partial scores map to
`hybrid`, and unmatched carriers remain explicitly `unclassified`.

Run the dataset-builder regression tests with:

```bash
uv run pytest
```

## Quarterly ULCC exit panel

The quarterly pipeline combines T-100 operating data with DB1B Market fare data.
Its main output is a market-quarter panel containing operating outcomes, fare
outcomes, treatment timing, and relative event time.

### Default exit definition

A carrier-market is classified as a candidate exit when:

- the carrier is Frontier (`F9`), Spirit (`NK`), or Allegiant (`G4`);
- it was active in each of the previous four quarters;
- it operated at least 12 departures during that pre-exit window;
- it records no service during the event quarter and four following quarters;
  and
- another carrier continues serving the market throughout those five quarters.

Markets are undirected airport pairs. For example, `ALB-MCO` and `MCO-ALB` are
treated as the same market. All thresholds and carrier codes can be changed with
command-line options.

### Download data and build the panel

```bash
uv run python expand_ulcc_dataset.py \
  --download \
  --start-quarter 2021Q1 \
  --end-quarter 2025Q2
```

Valid local Parquet is reused. Missing sources are downloaded and published only
after validation. DB1B source records require substantially more space than
route-level summaries.

Quarterly DB1B data ends at 2025Q2. Later T-100 quarters can be included, but
those observations will not have DB1B fare outcomes.

### Build from existing files

```bash
uv run python expand_ulcc_dataset.py \
  --start-quarter 2021Q1 \
  --end-quarter 2025Q2
```

The default input directories are:

```text
data/raw/t100
data/raw/db1b
```

To use a broader ULCC definition that includes Sun Country:

```bash
uv run python expand_ulcc_dataset.py --ulcc F9 NK G4 SY
```

Use `uv run python expand_ulcc_dataset.py --help` to see all threshold and path
options.

### Quarterly outputs

Results are written to `output/expanded_dataset` by default:

- `ulcc_exit_events.csv` — one row per qualifying carrier-market exit.
- `market_quarter_analysis_panel.csv` — market outcomes and treatment timing.
- `t100_carrier_market_quarter.csv` — standardized carrier-market operations.
- `diagnostics.json` — coverage, event counts, carrier codes, and exit rules.

The analysis panel retains never-treated and not-yet-treated markets.
`treatment_cohort` records the first qualifying ULCC exit in each market, while
`relative_quarter` measures event time around that exit.

### Build an automated control group

Match each first-treated market to routes that had the same ULCC carrier, met
the same pre-exit activity thresholds, retained the ULCC and another carrier,
and remained untreated throughout the comparison window:

```bash
uv run python match_ulcc_controls.py \
  --controls-per-treated 1 \
  --pre-event-quarters 4 \
  --post-event-quarters 4
```

Every matched stack is a balanced nine-quarter window: event times -4, -3, -2,
-1, 0, +1, +2, +3, and +4. The treated ULCC must be active in all four pre-event
quarters and absent in the event quarter and all four post-event quarters. Its
control ULCC must remain active throughout all nine quarters. Both treated and
control markets must have a panel observation in every quarter. Matching uses
only pre-exit operations, fares, distance, competition, and trends. For
airfare, the match distance also prioritizes the complete four-quarter
pre-exit fare path: its log-fare level and each quarter-to-quarter change.
Traffic is the strongest observed separator between exiting and continuing
ULCC markets in this sample. The distance weights emphasize market scale,
while retaining fares, competition, distance, and trends. Comparable pre-exit
fare paths are especially important to the event study, so the log-fare level
and each adjacent-quarter change receive the largest weights. The weights
affect selection only; every feature appears in the balance output.
The primary match does not reuse a control market across events. Independent
and multi-control sensitivity matches may reuse controls. The command writes
the following files under `output/expanded_dataset/control_matching`:

- `matched_control_pairs.csv` — selected controls, ranks, distances, and weights;
- `stacked_event_study_panel.csv` — a regression-ready cohort-stacked panel;
- `covariate_balance.csv` — standardized differences before and after matching;
- `matching_audit.csv` — eligible and selected control counts for every exit;
- `matching_features.csv` and `diagnostics.json` — reproducibility details.

The two period arguments define the fixed event window. Use an optional
`--max-distance` caliper after inspecting the initial distance and balance
diagnostics; events with no control inside the caliper remain explicitly
unmatched.

For the primary one-control design, controls are selected jointly to minimize
total within-risk-set distance while constraining every matching feature's
event-weighted mean difference to 0.05 of its pretreatment treated/eligible
pooled standard deviation. The reported post-match SMD can differ slightly
because it recomputes the pooled denominator on the selected controls. Use
`--balance-tolerance` to change the constraint. The optimizer uses only
pretreatment features and never uses the parallel-trends p-value or a
post-treatment outcome. `--disable-global-balance` restores independent
nearest-neighbor selection for sensitivity analysis. `--max-control-reuse`
relaxes the primary no-reuse constraint to a finite cap, while
`--allow-unlimited-control-reuse` removes it. Multi-control matches also use
independent selection.

The primary default uses one jointly selected control per event because it
produces better pretreatment balance in the current sample. Estimates using
three or five independently selected controls per event should be reported as
sensitivity checks rather than treated as interchangeable with the primary
specification.

### Run robustness checks selectively

The robustness runner requires an explicit list of checks, so it never launches
the spillover build or multiple regressions merely by being invoked. Install the
analysis dependencies with `uv sync --locked --python 3.11.5 --all-groups`.

The event study collapses each stack-quarter to the treated outcome minus the
weighted matched-control outcome. This is algebraically equivalent to the
individual-level stack-by-market and stack-by-quarter fixed-effects model while
avoiding rank deficiency from disconnected stacks. A cell enters only when the
treated outcome and every matched-control outcome are present; a singleton
cannot identify the effect. Dynamic effects use a pretreatment reference
quarter, and the parallel-trends check jointly tests the included leads.

Run the direct-outcome event study and its joint parallel-trends test:

```bash
uv run python run_ulcc_robustness_checks.py \
  --checks event-study parallel-trends \
  --outcomes log_average_fare
```

Run the event-quarter exclusion comparison without rebuilding the spillover
panel:

```bash
uv run python run_ulcc_robustness_checks.py \
  --checks drop-event \
  --outcomes log_average_fare log1p_t100_passengers
```

That comparison reports the average post-exit effect both with and without
event quarter zero. Specification-stability checks use complete matched cells
and strictly pretreatment covariates, then report an ordered ladder of models
and cross-specification evidence without declaring an estimate robust.

Test whether the airfare estimate is stable across progressively richer
matched-panel regression specifications:

```bash
uv run python run_ulcc_robustness_checks.py \
  --checks specification-stability \
  --outcomes log_average_fare
```

Detailed estimates, a cross-specification summary, and a confidence-interval
figure are written under
`output/expanded_dataset/robustness_checks/specification_stability`.

Run the more expensive demand-substitution check separately. It aggregates all
other routes sharing either endpoint with each treated and matched-control
route, excluding the anchor route itself:

A positive post-exit passenger or departure effect among neighboring routes is
consistent with demand substitution. The spillover result is a diagnostic,
not a separate source of causal identification.

```bash
uv run python run_ulcc_robustness_checks.py \
  --checks spillover \
  --spillover-outcomes \
    log1p_spillover_t100_passengers \
    log1p_spillover_departures
```

The default common event window is quarters -4 through +4, with -1 omitted as
the reference period. Change it explicitly with `--min-event-time` and
`--max-event-time`. Results are written to
`output/expanded_dataset/robustness_checks`. The parallel-trends output tests
the joint null that every included pretreatment lead is zero. The drop-event
output reports otherwise identical average-post specifications with and without
quarter zero.

### Build the airport-location table

Create an airport dimension for every origin and destination found in the T-100
and DB1B inputs:

```bash
uv run python build_airport_locations.py
```

The installed package also runs this command through
`uv run python -m airline_research.airports.cli` with the same options.

The command reuses the official BTS Master Coordinate Parquet, downloading it if
missing. Its logical source path is `data/reference/bts_master_coordinate.zip`.
It then writes:

- `output/airport_locations.csv` — one row per stable BTS AirportID, including
  latitude/longitude, airport and city-market names and IDs, state/country, UTC
  offset, closure status, source coverage, and match quality;
- `output/airport_locations_diagnostics.json` — input and match-coverage checks.

The join uses BTS AirportID whenever it is present. Airport code is a fallback
only, because three-character airport codes can change or be reused. Use
`--input` to scan a different set of BTS files, `--refresh-master` to fetch a
fresh coordinate table, or `--strict` to fail when any airport lacks valid
coordinates.

## Monthly exits by any airline

The monthly pipeline identifies carriers that stop serving an exact nonstop
airport pair for at least 12 consecutive months. Connecting itineraries are not
examined.

Marketing-carrier mode is the default. It attributes service to the airline that
sold the flight while retaining the physical operator separately, which avoids
mistaking a change in regional operating partner for a branded airline exit.

### Marketing-carrier analysis

Gather missing BTS Marketing Carrier On-Time data and create the reports:

```bash
uv run python identify_airline_route_exits.py --download-marketing-data
```

Later runs reuse local Parquet:

```bash
uv run python identify_airline_route_exits.py
```

By default, an event must have:

- at least 12 consecutive months without service;
- active service in all 12 months before the exit; and
- at least 10 performed flights during that pre-exit year.

The presence of another airline on the route is reported but is not required.
To require a competing airline in the exit-start month, run:

```bash
uv run python identify_airline_route_exits.py \
  --require-competing-airline-at-exit
```

### Operator-level analysis

To define exits using the physical operating carrier in T-100 data:

```bash
uv run python identify_airline_route_exits.py --carrier-level operator
```

Use `uv run python identify_airline_route_exits.py --help` for the complete set of
date, service-class, direction, threshold, and output options.

### Monthly outputs

The command creates:

- `output/airline_route_exits.txt` — a readable event-by-event report.
- `output/route_exit_summary_tables.xlsx` — an Excel workbook with `Exit Events`,
  `By Airline`, and `By Airport` worksheets.

For every exit, the reports identify other airlines serving the exact route in
the exit month and measure how long that alternative nonstop service continues.

## Supported input files

Both pipelines accept individual files or directories containing:

- `.csv`
- `.csv.gz`
- `.zip` archives containing CSV or text files
- `.parquet`

The loaders recognize common BTS header variants, including compact DB1B names
such as `MktFare` and `MktDistance`. If quarterly files do not contain both
`YEAR` and `QUARTER`, their filenames must include a token such as `2024Q3`.

Large inputs are processed in chunks. Only required columns are loaded, and
archives that clearly fall outside the requested date range are skipped.

## Project structure

```text
.
├── build_airport_locations.py
├── expand_ulcc_dataset.py
├── identify_airline_route_exits.py
├── collect_airline_business_model_data.py
├── score_airline_business_models.py
├── BUSINESS_MODEL_SPECTRUM.md
├── pyproject.toml
├── uv.lock
├── src.py
└── src/
    ├── airline_research/
    │   ├── airports/
    │   ├── business_model/
    │   ├── dataset_builder/
    │   ├── gathering/
    │   ├── route_exits/
    │   ├── shared_io/
    │   └── ulcc/
    └── src/
        └── __init__.py
```

The top-level scripts remain available for existing commands and notebooks.
Reusable functions can be imported from `airline_research.ulcc` or
`airline_research.route_exits`. Existing `src.*` imports and module commands
resolve through the compatibility package.

## Research guidance

Exit classifications should be manually audited before estimation. Temporary
suspensions, seasonal schedules, airport substitutions, and carrier-code changes
can resemble permanent exits.

Recommended sensitivity checks include:

- shorter and longer required absence windows;
- stricter pre-exit activity thresholds;
- alternative ULCC definitions;
- minimum market-size restrictions;
- directional versus undirected routes; and
- balanced event windows before and after treatment.

For staggered treatment designs, use an estimator designed for heterogeneous
treatment timing, such as Callaway-Sant'Anna or Sun-Abraham. A basic two-way
fixed-effects regression is not equivalent to those estimators.
