# Reports

`visualize` redraws reports from files already on disk. It runs no model and
downloads nothing.

```bash
uv run airline-research visualize
uv run airline-research visualize --only scoring
```

## Reports

`route_exits` needs only saved model results, `robustness_figures` only the
saved [robustness check](../robustness/README.md) tables, and `scoring` both
cleaned data and model results.

| `--only` | Reads | Writes under `outputs/` |
| --- | --- | --- |
| `route_exits` | Saved exit events and their run settings in `data/models/route_exits/` | `airline_route_exits.txt` and `route_exit_summary_tables.xlsx`; operator-level names end in `_operating` |
| `scoring` | Carrier-year measures in `data/cleaned/business_model/`; score tables and run settings in `data/models/business_model/` | `business_model_spectrum/business_model_spectrum.xlsx` and `diagnostics.json` |
| `robustness_figures` | Event study, spillover and specification stability tables in `data/models/ulcc/robustness_checks/` | PNG files in `ulcc/robustness_checks/` |
| `airports` | `data/raw/t100/`, `data/raw/db1b/` and the BTS master table in `data/raw/airports/` | `airport_locations.xlsx` and `airport_locations_diagnostics.json` |

## Airport locations

The `airports` report runs only when asked for by name; a plain `visualize`
leaves it out. It reads raw data, so fetch that first with `ingest`.

```bash
uv run airline-research visualize --only airports
```

## Failures

- A report that cannot be built does not stop the others. The command then exits
  non-zero.
- `robustness_figures` lists a table that was never saved as skipped. That is not
  a failure.

`route_exits`, `scoring` and `airports` take path options. See
`uv run airline-research visualize --only NAME --help`.
