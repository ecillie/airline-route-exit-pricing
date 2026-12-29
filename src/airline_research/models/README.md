# Models

Runs the analyses over the cleaned tables and writes Parquet tables, with JSON
settings or diagnostics, under `data/models/`. Run
[cleaning](../cleaning/README.md) first.

```bash
uv run airline-research model
uv run airline-research model --only ulcc_exits
uv run airline-research model --only flight_panel
uv run airline-research model --only thesis_construction
```

## Topics

| Topic | Reads | Writes under `data/models/` |
| --- | --- | --- |
| `route_exits` | `data/cleaned/route_exits/` | `route_exits/`: monthly exit events |
| `business_model` | `data/cleaned/business_model/` | `business_model/`: metric, index and carrier scores |
| `ulcc_exits` | `data/cleaned/ulcc/` | `ulcc/`: quarterly exits and market panel |
| `ulcc_matching` | `ulcc_exits` tables | `ulcc/`: matched controls and stacked panel |
| `ulcc_followup` | `ulcc_exits` and `ulcc_matching` tables | `ulcc/followup/`: weighted controls, censoring and estimates |
| `ulcc_thesis_adaptation` | `ulcc_exits`, `ulcc_matching` and `ulcc_followup` tables | `ulcc/thesis_adaptation/`: fare and airport demand checks |
| `flight_panel` | On-Time from the volume, `data/raw/`, `data/cleaned/route_exits/` and `business_model` scores | `flight_panel/`: flight, exit and carrier-type panel |
| `thesis_construction` | `data/cleaned/thesis_construction/` | `thesis_construction/`: nine model columns and summary statistics |

`flight_panel` runs only when named, so a plain `model` run leaves it out. It
reruns `route_exits` and writes diagnostics under `outputs/flight_panel/`. See
the [methodology](../../../docs/dataset-builder-methodology.md).

`thesis_construction` also runs only when named. It writes LaTeX tables under
`outputs/thesis_construction/`. See the
[run guide](../../../docs/thesis-construction.md).

## Run order

`ulcc_exits` -> `ulcc_matching` -> `ulcc_followup` -> `ulcc_thesis_adaptation`

- A rerun replaces the earlier tables. Copy results aside to keep them.
- `--only` uses whatever earlier runs left on disk.
- In a full run, a failed model skips the ones that depend on it. The others
  still run, and the command exits with an error.
- `ulcc_followup` stops if the last match used `--no-prospective-controls`.
- `ulcc_thesis_adaptation` stops unless its inputs hold 87 selected exits and
  741 fare cells.

## Monthly exits (`route_exits`)

An exit is a sustained gap in one carrier's service on an undirected airport
pair. It starts in the month after the carrier's last active month.

| Rule | Default | Option |
| --- | --- | --- |
| Carrier | Marketing (branded) carrier | `--carrier-level` |
| Active months in the 12 before the exit | 12 | `--min-active-months-before-exit` |
| Performed flights in those 12 months | At least 10 | `--min-performed-flights-before-exit` |
| Consecutive inactive months | At least 12 | `--min-absence-months` |
| Another airline in the exit month | Not required | `--require-competing-airline-at-exit` |

The carrier may return after the absence.

## Quarterly exits (`ulcc_exits`)

An exit is a ULCC's last departure from an undirected airport pair: it is never
active there again in the data. The exit quarter is the first inactive one.

| Rule | Default | Option |
| --- | --- | --- |
| ULCCs | `F9`, `NK`, `G4` | `--ulcc` |
| Quarters before the exit | 4 | `--min-pre-quarters` |
| Active quarters among them | 4 | `--min-pre-active-quarters` |
| Inactive quarters allowed among them | 0 | `--max-gap-quarters` |
| Departures across them, in total | At least 12 | `--min-pre-departures` |
| Quarters observed from the exit quarter on | At least 5 | `--min-post-quarters` |
| Quarters from the exit quarter on with another carrier | 5 | `--require-other-service-quarters` |

`ulcc_matching` has its own copy of the rule options from
`--min-pre-quarters` down, with the same defaults.

## Other defaults

| Topic | Default | Option |
| --- | --- | --- |
| `business_model` | Six indices from 20 measures; percentile ranks rounded to 3 places | `--percentile-decimals` |
| `business_model` | Scores carriers with missing measures | `--strict` |
| `ulcc_matching` | 1 control per exit, chosen from pre-exit information | `--controls-per-treated`, `--prospective-controls` |
| `ulcc_matching` | 4 quarters before and 4 after | `--pre-event-quarters`, `--post-event-quarters` |
| `ulcc_followup` | 5 controls from 25 candidates | `--control-count`, `--candidate-count` |
| `ulcc_followup` | Censors a control after 1 inactive quarter | `--censor-after-inactive-quarters` |

`uv run airline-research model --only TOPIC --help` lists every option.
`ulcc_thesis_adaptation` has none of its own.
