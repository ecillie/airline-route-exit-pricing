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
4. `src.dataset_builder.final_pipeline` combines quarterly On-Time, T-100,
   DB1B, route-exit, and business-model data into a research-ready flight
   panel with merge diagnostics.

The commands are lightweight entry points. Their implementations live under
`src`, with separate files for data loading, analysis, downloads,
configuration, scoring, and reporting.

## Airline business-model spectrum

This pipeline translates 20 airline product and organizational measures into
six indices (revenue, connectivity, convenience, comfort, aircraft, and labor)
and an overall score. As in the paper, zero is the LCC end of the spectrum and
one is the full-service-network-carrier (FSNC) end.

The scorer uses the paper's legacy Excel `PERCENTRANK` method across all
carrier-year observations for each measure. Measures where a larger value is
LCC-like (for example, fleet uniformity and aircraft utilization) are reversed.
Measures are averaged within each index, and the six indices receive equal
weight in the overall score.

Punctuality is attributed to the operating carrier by default, consistent with
the T-100 carrier basis. Use `--on-time-carrier-basis marketing` when the
research design instead calls for brand-level attribution.

### Collect the missing public inputs

The repository already contains T-100, DB1B, and limited marketing-carrier
files. The limited on-time files do not contain the delay fields required for
the convenience index. To download complete on-time files plus the Form 41
financial, employee, and fleet schedules for 2021-2025:

```bash
python3 collect_airline_business_model_data.py \
  --start-year 2021 \
  --end-year 2025 \
  --datasets on_time p12 p6 p10 b43
```

Add `t100` or `db1b` to `--datasets` when those inputs are missing. DB1B files
are very large; download only the years needed for the scoring window.
Existing ZIPs are reused only when their required columns pass validation.

### Build and score the carrier panel

```bash
python3 score_airline_business_models.py \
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

Python 3.10 or newer is recommended.

```bash
python3 -m pip install -r requirements.txt
```

Run commands from the project directory. By default, raw files are stored under
`data/raw` and generated results are written under `output`.

## Research-ready quarterly flight panel

The final dataset builder uses Marketing Carrier On-Time records as its
route-quarter-carrier observation universe and merges in T-100 operating
outcomes, DB1B nonstop fares, monthly route-exit events, and airline
business-model categories.

Run the complete local build from the project directory:

```bash
python3 -u -m src.dataset_builder.final_pipeline
```

The build uses existing local files and does not download data by default. It
expects complete monthly Marketing Carrier On-Time files for 2021-2025, annual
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
python3 -m unittest discover -s tests -v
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
python3 expand_ulcc_dataset.py \
  --download \
  --start-quarter 2021Q1 \
  --end-quarter 2025Q2
```

Valid existing ZIP archives are reused, so interrupted downloads can be resumed.
DB1B files are large and may require substantial disk space.

Quarterly DB1B data ends at 2025Q2. Later T-100 quarters can be included, but
those observations will not have DB1B fare outcomes.

### Build from existing files

```bash
python3 expand_ulcc_dataset.py \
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
python3 expand_ulcc_dataset.py --ulcc F9 NK G4 SY
```

Use `python3 expand_ulcc_dataset.py --help` to see all threshold and path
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
python3 match_ulcc_controls.py \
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
analysis dependencies once with `python3 -m pip install -r requirements.txt`.

Run the direct-outcome event study and its joint parallel-trends test:

```bash
python3 run_ulcc_robustness_checks.py \
  --checks event-study parallel-trends \
  --outcomes log_average_fare
```

Run the event-quarter exclusion comparison without rebuilding the spillover
panel:

```bash
python3 run_ulcc_robustness_checks.py \
  --checks drop-event \
  --outcomes log_average_fare log1p_t100_passengers
```

Test whether the airfare estimate is stable across progressively richer
matched-panel regression specifications:

```bash
python3 run_ulcc_robustness_checks.py \
  --checks specification-stability \
  --outcomes log_average_fare
```

Detailed estimates, a cross-specification summary, and a confidence-interval
figure are written under
`output/expanded_dataset/robustness_checks/specification_stability`.

Run the more expensive demand-substitution check separately. It aggregates all
other routes sharing either endpoint with each treated and matched-control
route, excluding the anchor route itself:

```bash
python3 run_ulcc_robustness_checks.py \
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
python3 build_airport_locations.py
```

The command downloads and caches the official BTS Master Coordinate table at
`data/reference/bts_master_coordinate.zip`, then writes:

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

Download missing BTS Marketing Carrier On-Time archives and create the reports:

```bash
python3 identify_airline_route_exits.py --download-marketing-data
```

Later runs can reuse the downloaded archives:

```bash
python3 identify_airline_route_exits.py
```

By default, an event must have:

- at least 12 consecutive months without service;
- active service in all 12 months before the exit; and
- at least 10 performed flights during that pre-exit year.

The presence of another airline on the route is reported but is not required.
To require a competing airline in the exit-start month, run:

```bash
python3 identify_airline_route_exits.py \
  --require-competing-airline-at-exit
```

### Operator-level analysis

To define exits using the physical operating carrier in T-100 data:

```bash
python3 identify_airline_route_exits.py --carrier-level operator
```

Use `python3 identify_airline_route_exits.py --help` for the complete set of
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
├── requirements.txt
└── src/
    ├── business_model/
    │   ├── cli.py
    │   ├── config.py
    │   ├── data.py
    │   ├── download.py
    │   └── scoring.py
    ├── bts.py
    ├── ulcc/
    │   ├── analysis.py
    │   ├── cli.py
    │   ├── config.py
    │   ├── data.py
    │   ├── download.py
    │   └── reporting.py
    └── route_exits/
        ├── analysis.py
        ├── cli.py
        ├── config.py
        ├── data.py
        ├── download.py
        └── reporting.py
```

The top-level scripts remain available for existing commands and notebooks.
Reusable functions can also be imported directly from `airline_research.ulcc`
or `airline_research.route_exits`.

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
