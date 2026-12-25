# ULCC reproduction

The `airline-research` options that select each ULCC design, and the order to
run them in. Results: [control designs](ulcc-control-designs.md),
[follow-up](ulcc-followup.md), [thesis checks](ulcc-thesis-checks.md).

The published numbers came from the
[older code](https://github.com/ecillie/airline-route-exit-pricing/blob/pre-restructure/ULCC_CONTROL_DESIGN_REVIEW.md)
and have not been reproduced with `airline-research`.

## Designs

Add the options to `uv run airline-research model --only TOPIC`.

| Design | `TOPIC` | Options |
| --- | --- | --- |
| Primary, balanced 1:1 (`primary`) | `ulcc_matching` | `--no-prospective-controls` |
| Independent nearest 1:1 (`independent`) | `ulcc_matching` | `--no-prospective-controls --disable-global-balance` |
| Balanced 1:1, reuse cap 2, tolerance 0.10 (`reuse2`) | `ulcc_matching` | `--no-prospective-controls --max-control-reuse 2 --balance-tolerance 0.1` |
| Balanced 1:1, distance caliper 1.5 (`caliper`) | `ulcc_matching` | `--no-prospective-controls --max-distance 1.5` |
| Independent nearest 3, equal weight (`three`) | `ulcc_matching` | `--no-prospective-controls --controls-per-treated 3` |
| Independent nearest 5, equal weight (`five`) | `ulcc_matching` | `--no-prospective-controls --controls-per-treated 5` |
| Pre-exit-only nearest 1:1 (`prospective_1`) | `ulcc_matching` | none |
| Pre-exit-only nearest 3, equal weight (`prospective_3`) | `ulcc_matching` | `--controls-per-treated 3` |
| Prospective sequential calibration, exit censored (`sequential_main`) | `ulcc_followup` | none |
| Sequential, distance penalty 0.50 (`distance_050`) | `ulcc_followup` | `--distance-penalty 0.50` |
| Sequential, censor after 2 inactive quarters (`two_inactive`) | `ulcc_followup` | `--censor-after-inactive-quarters 2` |
| Sequential, complete-set censoring (`complete_set`) | `ulcc_followup` | `--censor-mode complete-set` |
| Prospective fixed convex weights (`fixed_weights`) | `ulcc_followup` | `--disable-sequential-calibration` |

## Run order

Start with the raw BTS files from
[ingestion](../src/airline_research/ingestion/README.md).

```bash
uv run airline-research clean --only ulcc
uv run airline-research model --only ulcc_exits --start-quarter 2021Q1 --end-quarter 2025Q4
```

1. For each `ulcc_matching` design, run matching, then the three checks below,
   then copy the results aside.
2. Run `prospective_1` matching again.
3. Run the `ulcc_followup` designs, copying each aside. Run `sequential_main`
   last.
4. Run the thesis adaptation:
   `uv run airline-research model --only ulcc_thesis_adaptation`. It stops
   unless the follow-up tables hold 87 exits and 741 fare cells.

## Keep each result

Each run replaces the last one. For example, for `primary`:

```bash
dest=outputs/ulcc_reproduction/primary
uv run airline-research model --only ulcc_matching --no-prospective-controls &&
  uv run airline-research robustness --only event-study --outcomes log_average_fare log1p_t100_passengers log1p_departures &&
  uv run airline-research robustness --only parallel-trends --outcomes log_average_fare log1p_t100_passengers log1p_departures &&
  uv run airline-research robustness --only drop-event --outcomes log_average_fare log1p_t100_passengers log1p_departures &&
  mkdir -p "$dest/figures" &&
  cp -R data/models/ulcc/*.parquet data/models/ulcc/matching_diagnostics.json data/models/ulcc/robustness_checks "$dest/" &&
  cp outputs/ulcc/robustness_checks/*.png "$dest/figures/"
```

For a follow-up design, copy `data/models/ulcc/followup/`.

## Differences from the original commands

Each row selects the same matching, follow-up and check settings as the original
command. What you type differs:

- Prospective matching is now the default, so the six historical designs need
  `--no-prospective-controls`.
- `prospective_1` drops `--disable-global-balance` and
  `--allow-unlimited-control-reuse`; `prospective_3` drops only the second.
  Neither flag affects prospective matching.
- `robustness` takes `--outcomes` only with `--only`, so the three checks are
  three commands.
- Tables are Parquet.

The inputs can differ. The original commands read a retained panel through
`--input-dir`; `airline-research` reads the last `ulcc_exits` run. The original
inputs and exports were local, untracked folders and are not in this repository.
