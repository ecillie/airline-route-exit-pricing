# Robustness checks

Five checks on the matched ULCC-exit event study. Run the models first: the
checks read the tables in `data/models/ulcc/`. The separate
[thesis checks](#thesis-checks) run only when named.

```bash
uv run airline-research robustness
uv run airline-research robustness --only event-study
```

## Checks

Tables are written to `data/models/ulcc/robustness_checks/`, figures (PNG) to
`outputs/ulcc/robustness_checks/`.

| `--only` | Checks | Reads | Writes |
| --- | --- | --- | --- |
| `parallel-trends` | Joint test of pre-exit trends | `stacked_event_study_panel` | `parallel_trends_joint_tests.parquet` |
| `event-study` | Effect by quarter around the exit | `stacked_event_study_panel` | `event_study_coefficients.parquet`; a figure per outcome |
| `drop-event` | Post-exit effect with and without the exit quarter | `stacked_event_study_panel` | `drop_event_period_comparison.parquet` |
| `specification-stability` | The effect under six regression specifications | `stacked_event_study_panel` | `specification_stability/`: a table per outcome and a summary; a figure per outcome in the matching figures folder |
| `spillover` | Effect on neighbouring routes, those sharing an endpoint airport | `market_quarter_panel`, `matched_control_pairs` | `spillover_event_study_panel.parquet`, `spillover_event_study_coefficients.parquet`, `spillover_parallel_trends_tests.parquet`, `spillover_post_effects.parquet`; a figure per outcome |

## Thesis checks

`thesis_construction` runs the thesis's event study and its nine model columns
without 2022Q4. It reads `route_carrier_quarters` in
`data/cleaned/thesis_construction/`, writes `event_study` and
`model_columns_without_2022q4` to `data/models/thesis_construction/`, and LaTeX
tables to `outputs/thesis_construction/`. A plain `robustness` run leaves it
out. It takes no options and writes no manifest. See the
[run guide](../../../docs/thesis-construction.md).

```bash
uv run airline-research robustness --only thesis_construction
```

## Options

Options need `--only`. See
`uv run airline-research robustness --only NAME --help`.

- `--outcomes` applies to every check except `spillover`, which takes
  `--spillover-outcomes`.
- The event window defaults to quarters -4 to 4, with -1 as the reference.

## Failures

- A failed check does not stop the others. The command then exits non-zero and
  names each failed check.
- A check replaces its files only after all of it succeeds. A failed check leaves
  its earlier files as they were, so they may be stale.
- `run_manifest.json`, beside the tables, describes the latest run only: its
  settings, the files it wrote and `failed_checks`.
