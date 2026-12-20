# Repository instructions

## Owner exception to the global Python scope

This economics research repository distinguishes maintained software
infrastructure from scientific research. This is an explicit repository-owner
exception to the global instruction that all Python work must follow
`~/.codex/python-guidelines.md`, including the all-Python instructions supplied
in the session. For research work, the research guidance below replaces that
file's engineering process and mandatory verification checklist. Continue to
read the global guidelines before creating, editing, reviewing, debugging, or
executing Python code; reading them does not make research subject to that
engineering process. Preserve unrelated global and repository instructions.

Classify work by its purpose, not its file extension, directory, use of classes,
presence of tests, or frequency of execution. Research scripts remain research,
including code under `src/` and analyses run through a CLI. Code becomes subject
to engineering standards when it is deliberately turned into maintained
infrastructure or a deployed service. Reuse within a study alone does not make
an analysis maintained infrastructure.

## Maintained software infrastructure

Apply the global Python engineering guidelines to maintained ETL, data
ingestion, reusable operational pipelines, backend services, APIs, operational
tooling, and their tests. This includes the shared BTS gathering and storage
layer. Apply the guidelines' design, typing, layout, error handling, and testing
requirements, preserving compatible existing project conventions.

For engineering changes, run the required checks and address findings:

- `uv run ruff check`
- `uv run ruff format --check`
- `uv run ty check`
- `uv run pytest`

Also perform the global guidelines' diff review and any relevant repository
interface, packaging, or integration checks. Report verification that could not
be completed and distinguish pre-existing findings from new ones.

## Economics research

Exploratory analysis, data cleaning for research, econometric specifications,
estimation, simulations, model building, training, evaluation, robustness
checks, and research figures or tables are explicitly exempt from the global
Python engineering process. Study-specific transformations and analysis
pipelines remain research even when described as ETL or pipelines; maintained
shared ingestion and pipeline infrastructure follows the engineering section.

- Favor clear scientific code and quick iteration. Use straightforward scripts,
  functions, notebook cells, and comments explaining scientific choices when
  useful.
- Do not require architectural patterns, exhaustive typing, package
  restructuring, or the full Ruff/ty/pytest checklist for research changes.
  Do not refactor analyses merely to satisfy engineering conventions.
- Use focused validation appropriate to the analysis: for example, check merge
  keys and coverage, sample counts, missing values, units, estimation diagnostics,
  known cases, or sensitivity to assumptions. Run relevant existing tests when
  useful; a comprehensive software test suite is not a prerequisite.
- Preserve notebook structure, metadata, and outputs unless changes are
  necessary for the requested work. Avoid unrelated execution or output churn.
- Support reproducibility with random seeds where relevant and recorded inputs,
  sample definitions, specifications, model and training settings, dependency
  environment, and commands as appropriate. Explain material changes to results
  and report validation limits.

For mixed changes, apply engineering standards to infrastructure changes and
research guidance to scientific changes. State the classification when it is
material or ambiguous; do not expand an infrastructure edit into an unrelated
research refactor.

## Existing repository conventions and remaining tooling mismatch

Preserve the data/storage safeguards in `GATHERING_STORAGE_INVARIANTS.md`, the
scientific definitions in `DATASET_BUILDER_METHODOLOGY.md`, and the documented
study assumptions and limitations. Use the existing `uv` environment and locked
dependencies; respect the repository's Python version configuration rather
than introducing the global default version. Keep local source data and
research outputs safe, and follow the README's fresh-output-directory practice
for analysis runs that prohibit overwrites.

The README lists a full engineering verification sequence, and
`.github/workflows/python.yml` currently runs repository-wide Ruff, ty, and
pytest checks. Those existing automated gates remain configured as written;
this instruction file does not change tool coverage or CI. They do not impose
the global engineering process on research work. Report any conflict between
those gates and a research change rather than silently rewriting CI or
restructuring scientific code. Preserve unrelated instructions and report any
other remaining conflicts explicitly.
