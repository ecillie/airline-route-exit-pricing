# Python rules refactoring plan

Current candidate status and release-gate evidence are in
[PYTHON_MIGRATION_RELEASE_GATES_20261019.md](PYTHON_MIGRATION_RELEASE_GATES_20261019.md).
The checkpoints below record the migration's sequence and may show earlier
test counts or open work that the release record supersedes.

Prepared October 17, 2026. Status: phases 0 and 1 completed; phase 2 monthly, quarterly, control-matching, robustness, business-model scoring and collection, airport-location, gathering, dataset-builder module-command, and root-command slices are in progress. Phase 3 gathering-identity, shared-reader, transport, raw-acquisition, T-100/marketing/DB1B/Form/airport-master raw-provider, capacity/managed-path policy, lease-lifecycle, source-catalog, shared-filesystem-store, generation-store, retention-store, summary-retention integration, and source/view/summary/policy/operational-metadata validation slices are underway. The direct cache-to-storage and summaries-to-storage imports have been removed. Phase 4 now has ULCC source-selection, source-read, aggregation, standardization, exit-detection, eligibility-policy, and panel-construction roles, plus separate monthly episode-detection, source-selection, source-read, standardization, aggregation, window/continuation values, episode eligibility policy, and report table/text/workbook roles, checked against Phase 0. Matching now has typed risk-set/audit values and separate optimizer, eligibility, feature/balance, event-window, quarter-normalization, and stack-assembly modules, also checked against Phase 0. The previously broken monthly root command now imports the checkout's `src` package. See [phase 0 baseline](planning/refactor_phase0/README.md), [phase 1 tooling results](planning/refactor_phase1/README.md), [phase 2 results](planning/refactor_phase2/README.md), [phase 3 results](planning/refactor_phase3/README.md), and [phase 4 results](planning/refactor_phase4/README.md).

## Objective and boundaries

Bring the existing airline research codebase into compliance with `~/.codex/python-guidelines.md`, while preserving research calculations, supported workflows, source data, and exports. Refactor in reviewable stages with exact comparisons against the current working tree.

The supplied global AGENTS instructions and Python guidelines govern this review. No repository-local AGENTS.md was found. The Python guidelines explicitly defer tool configuration to another instructions file; none was supplied or found in this repository. Establish that configuration policy before selecting detailed Ruff rules or ty settings; do not invent a purported existing standard.

Read this alongside [the functionality preservation contract](planning/06-functionality-preservation-contract.md), [the storage roadmap](planning/README.md), and [Phase 6 verification](planning/phase6/results.md). These documents supply important existing compatibility constraints and evidence. They do not authorize running historical cleanup scripts or overwriting evidence.

The original planning pass produced this plan without changing production code or data. Subsequent authorized migration turns are implementing its phases in reviewable slices, with verification recorded under `planning/refactor_phase*/`.

Current tooling checkpoint: repository-wide Ruff lint, formatting, and ty pass for maintained files. The full application suite passes 181 tests without warnings. Dataset-builder, robustness, control-matching, and all gathering source-reader, summary, and storage tests now use pytest fixtures and assertions; the shared gathering unittest setup has been removed. Gathering source selection, bundle resolution, shared-reader discovery and reads, download capacity checks, storage reporting, maintenance, recovery, source conversion, cache-miss admission, typed-view reading, and prepared summaries can now use injected project paths and lifecycle state, while default callers retain the checkout roots; see [Phase 3 results](planning/refactor_phase3/README.md) and [Phase 6 test checkpoint](planning/refactor_phase6/README.md). Dataset-builder module commands accept explicit external input/output paths, retain no-argument effects, and show help without starting work. Maintained implementation now lives in `src/airline_research/` and uses package-relative imports throughout; a compatibility finder keeps existing `src.*` imports and module commands working. The migrated wheel/sdist builds, includes the source inventory, and passes installed new/old command runs against the small 83-archive external fixture with exact outputs apart from workbook timestamps. All three installed dataset-builder module commands now resolve no-argument paths under their working directory, and the installed final panel's no-argument output matches the prior wheel. See [Phase 5 package migration](planning/refactor_phase5/README.md). Remaining path-constant compatibility, the full research portfolio, runtime, and remaining Python-guideline gates are still open.

Python 3.14.8 now passes all 181 tests and exact bounded quarterly, business-model, matching, robustness, and 83-archive dataset comparisons. A full-default ULCC replay stopped at the preserved 5 GiB free-space guard during DB1B view preparation with about 5.6 GiB free; no numerical result was produced. The full portfolio and 3.14 default-runtime decision remain open; see the [runtime checkpoint](planning/refactor_phase1/README.md).

The failed full-default run updated `data/parquet/operations.json`, the cache's operational telemetry. The Phase 0 broad source-store hash check now reports that single difference; all 83 protected files and the other 5,678 source-store files are byte-identical. Future full-portfolio runs must use an isolated cache. Dataset-builder methodology prose has been moved to [durable documentation](DATASET_BUILDER_METHODOLOGY.md), leaving `flights_pipeline.py` without comments or function docstrings.

The control-matching rationale is now in the README, and gathering storage
guarantees are in [GATHERING_STORAGE_INVARIANTS.md](GATHERING_STORAGE_INVARIANTS.md).
The maintained package currently has no standalone code comments or
function/class docstrings; permitted module docstrings remain. Mutable
module-level objects and other structural rules still need an audit. The
control-matching weight table is now immutable. After the prose and weight
changes, Ruff lint and formatting, ty, 181 tests, the ten gathering command
cases, twelve matching exports, thirty robustness exports, twenty-five
business-model exports, and all saved public interfaces pass.

The visible module-level list, set, and dict literals in the maintained
package are now immutable tuples, frozensets, or read-only mappings. The
dataset-builder's 83-archive bounded final-panel fixture remains exact for
its workbook and five diagnostics after the column/key conversions. This is
an audit of literal constants, not proof that all import-time state and
configuration patterns satisfy the new rules; the lease thread-local and
historical compatibility adapters still need explicit review.

Six older frozen public data classes now have slots. Their positional
constructors remain for the saved interface contracts, so they are explicit
exceptions to the new keyword-only preference. Diagnostics serialize the
slotted values through `dataclasses.asdict`, preserving their prior fields.
The exact Phase 0 comparisons still pass for four quarterly, twelve matching,
twenty-five business-model, and thirty robustness exports, as do 181 tests,
Ruff, ty, and the interface verifier. The saved contract also includes the
unannotated `gather_data.main(argv=None)` signature; annotating it failed that
gate, so it remains an explicit typing exception pending a versioned API
decision. Gathering's shared thread-local lease record remains a separate
state exception: replacing it per call would break nested ownership and the
active download guard.

Module path constants now use the absolute import loader path directly rather
than resolving filesystem links during import. The call-time project-path
factories still perform checkout detection when invoked. After this change,
Ruff, format, ty, 181 tests, the saved interface gate, the historical
`src.*` final-panel command, and the bounded 83-archive workbook plus five
diagnostics all pass. A symlinked checkout could expose different textual
default paths because the old constants followed links at import; this case
has not been validated and remains a compatibility risk. The shared lease
thread-local and legacy alias registration are still explicit import-time
state exceptions.

An initial GitHub Actions workflow now runs the locked Python 3.11.5 Ruff,
format, ty, and pytest gates, builds the distributions, and checks canonical
and legacy imports from an isolated wheel installation outside the checkout.
The equivalent local checks pass: 181 tests, clean Ruff and ty, a wheel and
sdist build, and the external import/resource smoke check. The workflow itself
has not yet run on GitHub. The full research portfolio, broader installed
workflows, complete structural-rule audit, Python 3.14 default decision, and
recorded compatibility exceptions remain open. Current free space is about
5.1 GiB, too close to the 5 GiB cache reserve for a full-default replay; the
tracked raw archives currently appear deleted in the worktree as well.

The next structural audit found nine dataclasses without the prescribed
`frozen=True, kw_only=True` combination: six are the recorded positional
production API exceptions, and three are mutable recording fakes in tests.
The maintained package's module assignments have no list, set, or dict
literals; the shared lease thread-local remains the concrete mutable
module-level exception. Explicit `None` checks now govern checkout-root
selection and retained gathering generations. The 181 tests, 155 signature
contracts, ten gathering command cases, Ruff, formatting, and ty pass after
this change. This inventory does not yet prove compliance with the remaining
control-flow, error, CLI, or fixture rules.

The public interface verifier no longer imports the ignored Phase 0 planning
tree. Four contract snapshots are byte-identical copies under
`tests/contracts/`, and CI is configured to run the verifier. A minimal
temporary source copy without `planning/` or `data/` passed the 155-signature/six-constructor/
seven-export/seven-parser verifier, ty, and all 181 tests. The rebuilt wheel
contains neither the contract snapshots nor historical planning files. This
promotes the interface gate into the reproducible checkout, but does not yet
promote the full analytical comparison portfolio.

Airport input discovery and identifier-column CSV/ZIP/Parquet reading now live
in `src/airline_research/airports/source_service.py`; the root script keeps its
saved `discover_files` and `read_input_chunks` signatures. The installed
service resolves the current project cache root at call time. Four airport
process scenarios and six exports match Phase 0 exactly, including strict and
invalid-chunksize failures. A separate wheel installation discovered and read
an external CSV while excluding its Parquet cache. The full suite now passes
182 tests, and Ruff, formatting, ty, all saved interfaces, and the wheel/sdist
build pass. The airport dimension calculation, endpoint evidence collection,
and BTS master-table loader now live in `airports/dimension.py`,
`observations.py`, and `source_service.py`. The root functions keep their saved
signatures and delegate to those package modules. After each move, the four
Phase 0 airport process scenarios and six exports remained exact. The command
parser and output publication now live in `airports/cli.py`, and the
download/cache adapter lives in `airports/acquisition.py`. The root script is
a compatibility entry point with its nine saved public signatures. A fresh
wheel ran `airline_research.airports.cli` outside the checkout; its matched
scenario process output, CSV, and diagnostics were byte-for-byte equal to the
root command at the same paths. The four archived airport scenarios and six
exports remain exact after this final move. Installed strict-failure and
invalid-chunksize cases also match the root command. The full 182-test suite,
Ruff, formatting, ty, interface verifier, and wheel/sdist build pass.

The gathering parser, output functions, and command composition now live in
`airline_research.gathering.cli`. `gather_data.py` keeps its saved public
signatures as a checkout compatibility entry point, including the recorded
unannotated `main(argv=None)` exception. All ten archived gathering command
cases match exactly, with storage capacity normalized. A fresh wheel runs the
installed gathering help and read-only storage report from outside the checkout,
using that working directory as its project root. CI now checks installed
gathering help and storage reporting. The full 182-test suite, Ruff, formatting, ty, interface
verifier, and wheel/sdist build pass locally. The complete research portfolio,
structural-rule audit, compatibility exceptions, and Python 3.14 default
decision remain open; current space is too close to the 5 GiB reserve for the
full replay.

The monthly route loaders, marketing download adapter, and quarterly download
adapter now convert legacy `argparse.Namespace` inputs to frozen options at
their public boundary. Their internal functions accept options only. Each
adapter reads just the fields its historical operation needs, so callers that
constructed a partial Namespace remain supported. The monthly marketing and
operator process comparisons each retain exact events, text, workbook, and
stdout/stderr; the bounded quarterly process and four exports remain exact.
Direct partial-Namespace calls now have regression tests for the two monthly
loaders and quarterly period selection. Marketing and quarterly download
adapters still need isolated download-path compatibility checks. The full
185-test suite, Ruff, formatting, ty, and saved interface contracts pass. All
83 protected files remain unchanged; `data/parquet/operations.json` remains
the sole difference among 5,679 source-store records.

An import-time path audit found eight remaining `Path(__file__).resolve()`
calls in seven maintained modules, despite the earlier path checkpoint. They
now use absolute loader paths without resolving filesystem links during import.
All seven checkout roots still match the repository root; the installed wheel
uses the working directory for gathering and dataset command defaults. Thirty
focused tests, all 185 application tests, ten gathering command comparisons,
Ruff, formatting, ty, the saved interface verifier, and wheel/sdist build pass.
The remaining `Path(__file__).resolve()` calls in `paths.py` run only when path
factories are called. Symlinked checkout textual defaults remain unverified.

The archived Phase 2 `compare_dataset_entries.py` still points directly to
`src/dataset_builder/*.py`, which no longer exists after the package move.
Running it now reports six false cases before it can compare command behavior;
its historical result remains a capture of the old layout. Current command
tests and installed fixture checks cover the migrated commands. Free space is
now about 4.9 GiB, below the gathering reserve.

The three historical no-argument dataset command effects have now been
recaptured from the Phase 0 scripts with isolated temporary paths and saved in
`tests/contracts/dataset_entry_defaults.json`. The maintained pytest comparison
exercises the final package layout with injected computations and matches the
same build/read/match/write events, return codes, and output streams. The earlier three
ignored-argument cases are historical: new parsers reject unknown options, and
current CLI tests check help and rejection. This closes the default-command
comparison gap without requiring ignored `planning/` files in CI; the full
analytical portfolio comparison remains open. The full 188-test suite, Ruff,
formatting, ty, and saved interfaces pass; all 83 protected files remain
unchanged, with only the previously recorded operational telemetry difference
among 5,679 source-store files.

The two legacy download adapters now have offline regression cases for partial
`argparse.Namespace` inputs and inclusive month/quarter ranges crossing a year
boundary. They exercise dispatch without network access or source-data changes.
The full suite passes 190 tests; Ruff, formatting, ty, and the 155-signature,
six-constructor, seven-export, seven-parser interface gate pass. Available space
is now about 29 GiB, above the 5 GiB gathering reserve. The raw ZIP deletions
predate the Phase 0 baseline; retained Parquet generations remain available.
The full portfolio still requires an isolated cache and exact output comparison.

The full-span ULCC default and recorded historical-rule commands have now run
against a private copy of the retained Parquet cache. All eight CSV/JSON exports
match the preserved Phase 6 SHA-256 hashes and byte counts exactly under both
Python 3.11.5 and 3.14.8; see [the replay record](FULL_ULCC_REPLAY_20261018.json).
The default panel has 745,899 rows through 2025Q4, with DB1B fare coverage
ending at 2025Q2. A fresh preservation check found all 83 protected files
unchanged and only the already recorded `data/parquet/operations.json` telemetry
difference among 5,679 source-store records. The rest of the full research
portfolio, including monthly, business-model, downstream matching/robustness,
and installed-package replay, remains open.

The full-span monthly operator command now matches the preserved 437-episode
text report byte for byte. Its three workbook sheets have identical cells and
dimensions. The first isolated run differed across most workbook XML members
because the locked environment lacked `lxml`, which OpenPyXL uses for XML
serialization. After adding `lxml==6.1.3` through `uv add` and regenerating the
compatibility requirements export, both Python 3.11.5 and 3.14.8 produce a
workbook whose package members match Phase 6 except for the previously allowed
`docProps/core.xml` creation timestamp. See [the operator replay record](FULL_OPERATOR_REPLAY_20261018.json).
The monthly marketing modes and the remaining portfolio are still open.

The full 2021–2025 business-model build covers 302 carrier-years and 68
carriers. Its nine built exports and the eight strict rescoring exports match
all 17 preserved Phase 6 SHA-256 hashes and byte counts under both Python
3.11.5 and 3.14.8; see [the spectrum replay record](FULL_SPECTRUM_REPLAY_20261018.json).
The monthly marketing modes, downstream matching/robustness, combined panel,
installed-package checks, and remaining Python-rule audit are still open.

The full 2021–2025 monthly marketing default command now matches the preserved
343-episode text report exactly under Python 3.11.5 and 3.14.8. Every workbook
package member matches except the previously allowed `docProps/core.xml`
creation timestamp; see [the monthly replay record](FULL_MONTHLY_REPLAY_20261018.json).
Bounded monthly modes and the downstream portfolio still require replay.

A newly built wheel was installed into a fresh Python 3.11.5 environment outside
the checkout. Canonical and legacy imports, the packaged source inventory,
installed path resolution, and `lxml` workbook serialization passed. Its
full-default ULCC command used the isolated retained cache and produced the
same four Phase 6 export hashes; the result is included in the
[ULCC replay record](FULL_ULCC_REPLAY_20261018.json). Other installed workflows
remain open.

The full control-matching matrix now matches all 42 preserved exports under
Python 3.11.5 and 3.14.8, including the primary, caliper, independent,
multiple-control, and reuse settings. The invalid-window case raises the same
`ValueError` and message under both interpreters; see [the matching replay
record](FULL_MATCHING_REPLAY_20261018.json). Downstream robustness produces 41
byte-identical analytical CSV/PNG files under both interpreters. Its eight
manifests contain the isolated output paths; after rebasing only those path
strings, their remaining fields and file order match Phase 6 exactly. See
[the robustness replay record](FULL_ROBUSTNESS_REPLAY_20261018.json). Bounded
monthly modes and the combined dataset have also been replayed: the four
monthly mode reports match exactly, and their workbook package members match
except for the established `docProps/core.xml` timestamp exemption under both
interpreters; see [the monthly modes record](FULL_MONTHLY_MODES_REPLAY_20261018.json).
The combined panel's five diagnostics exports match exact hashes under both
interpreters, and its workbook has the same sole timestamp difference; see
[the combined replay record](FULL_COMBINED_REPLAY_20261018.json). The airport
portfolio, remaining bounded modes, broader installed workflows, and the
Python-rule audit still require verification. The bounded business-model mode
with edited CBD distances and strict rescoring also matches all 17 preserved
export hashes and byte counts under both interpreters; see
[the spectrum modes record](FULL_SPECTRUM_MODES_REPLAY_20261018.json).
All twelve custom-input invocations across CSV, compressed CSV, ZIP, and
Parquet now pass under both interpreters. Their 24 non-workbook exports match
exact hashes and byte counts per runtime; eight workbooks per runtime differ
only in the allowed creation timestamp. See
[the custom-input record](FULL_CUSTOM_INPUTS_REPLAY_20261018.json). Ten invalid-input
cases also preserve exact exception modules, classes, and messages under both
interpreters; see [the failure record](FULL_FAILURES_REPLAY_20261018.json).
The full airport portfolio scans 130,194,862 rows from 23 managed files and
produces 1,815 rows. Its bounded strict case scans 3,139,631 rows and produces
429 rows. Under both interpreters, the CSVs match the preserved hashes and
byte counts after rebasing only the isolated root in `source_files`; all
non-path diagnostics match. See [the airport record](FULL_AIRPORTS_REPLAY_20261018.json).
The bounded ULCC case produces 80 exit events and a 247,535-row panel. All
four exports match the preserved hashes and byte counts under both interpreters;
see [the bounded ULCC record](FULL_ULCC_BOUNDS_REPLAY_20261018.json). The
planned Phase 6 analytical replay matrix is now complete.

The current maintained package and tests have no occurrences of the guideline's
mechanically prohibited future imports, lambdas, static methods, `while True`,
`__post_init__`, `object.__setattr__`, `ClassVar`, or unstructured task creation.
Eighteen `argparse.Namespace` mentions remain in production, including parser
boundaries and legacy adapters. Their public-interface implications require a
review before those adapters can be removed. This scan does not substitute for
the remaining structural audit of control flow, test fixtures, and compatibility
exceptions.

The built wheel now has a clean installed Python 3.14 environment in addition
to the earlier Python 3.11 installation. Canonical and legacy imports resolve
from site-packages, the packaged source inventory is present, test support is
absent, and the legacy final-panel module command shows help. Installed commands
from outside the checkout match the preserved outputs for the four custom input
formats, bounded business-model scoring, bounded strict airports, the full
combined panel, primary matching, full robustness, and full monthly marketing.
The Python 3.11 wheel also matches full-default ULCC and the custom input
matrix. See [the installed-wheel record](INSTALLED_WHEEL_REPLAY_20261018.json).

Two gathering manifest-reader loops now use short-circuiting part validation.
After this change, Ruff, format, ty, and 192 tests pass under both Python 3.11
and 3.14; the bounded managed-airport CSV remains exact after path rebasing.
The wheel was rebuilt and reinstalled with the edited source. Two Hypothesis
properties cover BTS header normalization and undirected airport-pair
symmetry. All 83 protected research files retain their Phase 0 hashes; the
only changed source-store record is the previously known operations telemetry.
The full analytical portfolio and broad installed suite must be replayed
against this latest cache code identity before release. See
[the rule audit checkpoint](PYTHON_RULE_AUDIT_20261018.md).

## Review baseline

The application and top-level tests comprise 52 Python files and 11,884 lines: 360 function definitions, 139 without return annotations, 35 future imports, 37 lambdas, and 91 function docstrings. These are AST inventory counts, not a lint report or a claim that every annotated function is fully typed. No async functions were found in this scope.

Reviewed the package and entry-point inventory, configuration and public exports, CLI orchestration, shared readers/downloads, gathering publication and retention, summary identities and serialization, dataset merging and attribution, monthly/quarterly exit definitions, scoring, matching, robustness, reports, and the six application test modules. Examined the existing preservation contract and Phase 6 results/reproduction instructions. Historical Python scripts under ignored `planning/` were inventoried separately; their complete internals were not audited for compliance.

| Area | Current evidence | Refactoring implication |
| --- | --- | --- |
| Environment | Only `requirements.txt`; no pyproject, uv lockfile, Python declaration, or CI configuration found. README recommends Python 3.10+ and bare Python/pip commands. | Make execution reproducible before broad syntax or typing changes. Target 3.14 under the new rules, with a separate compatibility gate. |
| Packaging | `src` itself is the imported package; imports use `src.ulcc`, `src.gathering`, etc. README also advertises `airline_research` imports that the current tree does not provide. | Install a real package under `src/airline_research/`; preserve existing imports and module commands during migration. |
| Gathering | `src/gathering/cache.py:27–34` derives repository paths, creates thread-local state, and reads its own file at import. `summaries.py:22–27` scans/hashes application files at import. | Inject paths, lifecycle resources, and implementation identity; support installed distributions without losing invalidation guarantees. |
| Persistence | Cache, storage, and summary modules call one another's private helpers. Manifests and nested results are largely untyped dictionaries. | Extract narrowly scoped storage interfaces and validate persisted shapes without changing accepted legacy records. |
| Configuration | Global sets/dicts in route configuration, business-model metric tables, matching feature weights, and dataset merge definitions. Existing dataclasses use only `frozen=True`. | Separate tunable options, identifiers, fixed schema order, and catalogs; use immutable values with explicit ownership. |
| CLI boundaries | Namespace objects reach data loaders, download functions, reporting, and business-model `run`. `gather_data.main` builds its parser inline. | Convert parsed arguments immediately into frozen options; isolate compatibility adapters where public interfaces require them. |
| Orchestration | Monthly `main` and `run_analysis` duplicate loading and exit detection. Dataset-builder exit integration synthesizes CLI arguments. | Introduce one typed use case shared by command and library callers, preserving whether each path writes reports. |
| Concentrated modules | Business-model data: 1,008 lines; control matching: 1,033; flights pipeline: 925; robustness: 794; airport script: 750. | Split by responsibility around stable seams; avoid arbitrary size-based splitting or rewriting numerical algorithms. |
| Errors/output | Generic exceptions, broad cache-miss catches, print-based progress/retries, repeated wrapper error handling, bare exit integers. | Typed failures and policies internally; centralized CLI translation/logging with explicitly resolved compatibility differences. |
| Tests | Six unittest modules, shared fixture inheritance, global monkeypatching, inline scenario construction, test-local imports, process workers and crash injection. | Move to pytest fixtures and injected fakes while retaining real storage/process tests and their synchronization guarantees. |
| Historical tools | `planning/` is ignored and contains runnable validation/benchmark scripts plus frozen reference code. Duplicate `test_validation.py` modules collide during default collection. | Configure application test discovery; promote maintained comparison tools separately; preserve frozen historical code as evidence. |

### Verification performed for this plan

Commands used `uv` with an isolated temporary cache and `--offline`; no dependencies were installed.

| Command | Observed result |
| --- | --- |
| `uv run --offline pytest tests` | **59 passed**, two pandas FutureWarnings, 9.75 seconds. |
| `uv run --offline pytest` | Collection failed: `planning/phase5/test_validation.py` and `planning/phase6/test_validation.py` share an import name. It reported 63 collected items before failing; this is not a passing 63-test run. |
| `uv run --offline ruff check` | Could not start: Ruff unavailable. |
| `uv run --offline ruff format --check` | Could not start: Ruff unavailable. |
| `uv run --offline ty check` | Could not start: ty unavailable. |

The available pytest execution used Python 3.11.5 and pytest 8.4.2, inherited from the ambient environment because this repository has no managed project. This establishes a limited behavioral baseline, not Python 3.14 readiness or a reproducible environment. The warnings originate at `src/ulcc/control_matching.py:327`, concerning future object-dtype downcasting behavior.

The Phase 6 report records 133 public signatures, seven parser contracts, exact portfolio comparisons, 164 source generations, and protected-file hashes. Those are historical results, not checks rerun for this plan. Full portfolio jobs and source hash verification were not rerun; some documented jobs take many minutes and require isolated writable fixtures.

## Compatibility decisions to settle before affected edits

The new rules and the old interface contract cannot all be satisfied by mechanical replacement. Keep the following decisions visible rather than silently weakening either requirement.

1. **Public constructors and signatures.** Adding `kw_only=True` changes existing positional dataclass constructors, including `ExitRules`, `MetricSpec`, `MatchSettings`, `EventStudySettings`, `ScoreResults`, and `DownloadSpec`. Adding slots also changes introspection. Preserve existing APIs through narrow legacy facades while introducing compliant internal values, or explicitly authorize an API migration. Temporary facades are tracked exceptions, not full compliance. Do not rename established public functions merely to satisfy verb naming.
2. **Namespace APIs.** `parse_args`, route loaders, report writers, and download orchestration currently expose Namespace-based interfaces. New code must keep Namespace inside `main`; preserving those public interfaces requires legacy adapters outside the new core. Resolve whether adapters may remain or the interfaces may change before claiming repository-wide compliance.
3. **Errors and diagnostics.** `parser.error`, logging to stderr, domain exception classes, and traceback logging can change exception types, stream placement, message prefixes, and failure behavior. Record current subprocess behavior first. Preserve compatibility at legacy boundaries where possible; document and obtain a decision for unavoidable observable changes before implementing them.
4. **Runtime and dependencies.** Python 3.14 is the guideline default, not the current runtime. Introduce a same-runtime structural baseline first. Treat interpreter/package upgrades as a distinct experiment: dependency versions affect pandas inference, solver choices, regression results, serialization, and cache identity. Do not attribute changed numerical results to a harmless refactor.
5. **Historical evidence.** Frozen `planning/**/reference_code` must remain byte-identical. It is archival input, not maintained application source. Copy needed harness behavior into a maintained location rather than formatting or modernizing archived code. Obtain a scope decision if literal compliance of every historical file is required; do not silently exclude maintained scripts.
6. **Repository paths.** Existing code derives roots from source-file parents, while commands also accept paths relative to the working directory. A wheel cannot recover the repository root from its package location. Supply an explicit project-paths value from the application edge and preserve existing checkout behavior through adapters; define installed-command behavior before release.
7. **Code prose.** New rules prohibit ordinary comments and function/class docstrings. Move valuable methodology explanations into Markdown before removal. Retain user-marked `::marker-name::` comments. Module docstrings remain allowed; preserve argparse help currently derived from them.

Planning may proceed with these decisions recorded. Implementation of a dependent breaking change must wait for its decision; independent baseline and internal work need not stop.

## Intended architecture

Use `src/airline_research/` for the installed application. Retain the established concepts `gathering`, `business_model`, `route_exits`, `ulcc`, and `dataset_builder`; add `airports` for the large airport-location implementation. Keep current names where they remain useful and compatible.

Within each concept, use the prescribed role names only where the role actually exists:

- `domain.py`: frozen, slotted, keyword-only options and values; enums for closed identifier/status sets.
- `schemas.py`: validated external JSON/configuration shapes, using Pydantic or msgspec as appropriate after dependency evaluation.
- `policy.py` and `errors.py`: invariant checks returning typed violations, and exceptions retaining typed keyword fields.
- `repository.py` or `store.py`: file/network persistence behind minimal runtime-checkable Protocols.
- `services.py` or `use_cases.py`: orchestration over injected collaborators, plus pure module functions where objects add no guarantee.
- `util.py`: concept-specific pure transformations; extract submodules under a role directory only as needed.
- `cli.py`: parser, immediate options conversion, error translation, logging setup, and exit code.

Create shared scaffolding for common paths, filesystem publication, hashing, source reading, and HTTP transport where semantics really match. Keep source-specific alias order, first-member versus all-member reading, required-column rules, time filters, carrier attribution, and chunk arithmetic owned by the consumer.

Keep pandas DataFrames at analytical boundaries. A frozen dataclass containing a mutable DataFrame does not make the frame immutable: define ownership/copy behavior and verify callers cannot accidentally mutate cached or shared state. Do not wrap every table in a new object or validate hundreds of millions of rows through Python models. Validate configuration/manifests at boundaries and preserve vectorized table validation.

Runtime resources belong to explicitly created services/context managers, never module globals. A frozen orchestrator can hold injected resource handles; document their lifecycle rather than claiming the handles are immutable. Thread/process lease state must remain isolated, reentrant where currently supported, and safe when iterators close out of order.

## Implementation sequence

Each phase is a separate reviewable change or small series of changes. Pair relevant test migration with the implementation rather than leaving all test work until the end. Do not combine package moves, numerical rewrites, and dependency upgrades in one change.

### Phase 0 — Freeze the actual starting point

**Priority:** P0. **Dependency:** none.

- Capture the current working tree, not just HEAD: it already includes modified application files, untracked gathering code/tests, and tracked ZIP deletions from earlier work. Preserve all existing changes; do not reset, stage, or recreate removed ZIPs.
- Record interpreter and installed dependency versions, public signatures and re-exports, dataclass constructor behavior, parser actions/defaults, stdout/stderr, exceptions, exit codes, output schemas, and protected-file hashes.
- Write fresh baseline artifacts to a new refactor-specific directory. Preserve old evidence and its literal path assumptions.
- Establish isolated source fixtures and output destinations. Never run reference/benchmark cleanup utilities against production data.
- Inventory which historical tools remain maintained and which files are frozen references. Add current-worktree capture because Phase 6 evidence binds a historical snapshot.

**Exit gate:** reproducible baseline instructions, passing 59-test application baseline, a concrete compatibility matrix, and recorded decisions from the preceding section for the first affected phase.

### Phase 1 — Establish managed tooling and reliable discovery

**Priority:** P0. **Dependency:** Phase 0.

- Add `pyproject.toml`, project metadata, runtime dependencies, a development group containing pytest/Ruff/ty/Hypothesis, a uv lockfile, and a declared interpreter target. Use `uv add` for dependency changes and uv for every execution.
- First reproduce the current dependency environment as closely as possible; record constraints that cannot resolve. Then build the Python 3.14 candidate environment separately. Verify wheel availability and actual dependency support rather than assuming minimum versions in `requirements.txt` suffice.
- Set pytest discovery to maintained top-level `tests/`. Historical validation modules must run through explicit, separate commands or a promoted maintained harness, not accidental root discovery.
- Set explicit tool scopes for maintained application, test support, tests, and promoted validation scripts. Exclude immutable historical references intentionally and document why.
- Establish the applicable configuration policy, then configure Ruff and ty. Record all initial findings; do not insert blanket ignores or reduce checking to touched files to manufacture a green baseline.
- Decide whether `requirements.txt` remains a generated compatibility export; avoid two independently edited dependency sources.

**Exit gate:** `uv sync --locked` reproduces the environment, ordinary pytest collection works, baseline lint/type findings are recorded, and interpreter/dependency comparison results distinguish environment changes from source changes. No assertion that all checks pass until findings are actually fixed.

### Phase 2 — Add compliant values and one CLI-to-service boundary

**Priority:** P1. **Dependency:** Phase 1 and interface decisions.

- Introduce frozen, slotted, keyword-only values for paths, reader/cache options, retry options, monthly/quarterly analysis options, matching, scoring, downloads, and export destinations. Use tuples/frozensets for collections and avoid mutable defaults.
- Preserve defaults exactly, including 250,000-row readers, the 256 MiB shared view budget, the 5 GiB free-space reserve, exit thresholds, feature order/weights, and separate On-Time source definitions.
- Use enums only for genuinely closed sets such as carrier basis, source kind, check names, scoring index, and exit codes. Do not close the set of airline codes, arbitrary outcome columns, or accepted custom inputs.
- Move catalog dictionaries into clearly owned catalog services; preserve order. Enum identifiers must not carry data. Keep fixed column ordering explicit rather than turning every schema string into a configurable option.
- Add policy checks returning violations and typed exception constructors. Keep conversion/validation at boundaries without expanding validation beyond current accepted inputs.
- Refactor monthly route-exit orchestration first: share a typed use case between `main` and `run_analysis`, while preserving the latter's no-report behavior. Convert downstream loaders/download/report writers to options internally.
- Apply the same pattern to ULCC, matching, robustness, business-model scoring/collection, gathering, airport commands, and dataset module entry points. Put `build_parser()` at module level; standardize `main(argv: Sequence[str] | None = None) -> int` and module guards.
- Configure logging only in main. Keep result output on stdout and move diagnostics through lazy logger arguments under the agreed stream contract. Retain current selective robustness execution; invoking the runner must not trigger unrequested checks.

**Exit gate:** parser/signature/subprocess contract comparisons pass for migrated commands, legacy exceptions are recorded explicitly, and tests call the typed use case without constructing Namespace or synthesizing CLI arguments.

### Phase 3 — Extract shared I/O and make gathering lifecycle explicit

**Priority:** P1; highest behavioral risk. **Dependency:** typed options, baseline storage/process tests.

- Refactor `src/bts.py` and duplicated airport/download helpers into shared reader/transport/publication primitives. Retain thin adapters for different consumer contracts.
- Break dependency cycles: gathering currently dispatches into concept downloads, and concept downloads call back into gathering. Inject raw acquisition at composition time so raw providers do not know about cache admission.
- Split gathering into domain/schema, storage, policy, and service roles. Replace cross-module private helper calls with intentional public interfaces, not a large generic repository abstraction.
- Replace module path constants/thread-local state with injected project paths, lifecycle resources, clocks, and identity providers. Keep per-process/thread ownership and out-of-order iterator closure semantics intact.
- Remove import-time source reads/hashing. Bind implementation identity once when constructing a service, including all relevant loaded code, schemas/configuration, manual/reference dependencies where applicable, and dependency versions. Test changed installed-package code and moved file paths. Do not weaken invalidation to a hand-maintained version string.
- Validate source, pointer, typed-view, summary, policy, and operational metadata shapes while preserving the wire format and existing corrupt-cache fallback behavior. Avoid stricter coercions that make previously rejected values silently valid.
- Preserve publication fsync/rename order, lock ordering, active-reader pins, crash recovery, retained generations, symlink/path protections, summary priority, budget accounting, and temporary oversize views.
- Annotate context managers as generators and expose resources only inside their guards. Use named callable objects/functions for deferred fetch/build actions instead of lambdas or proliferating partials.
- Expect code identity changes to invalidate rebuildable caches. Separate that expected rebuild from a storage migration; do not delete permanent source generations or clear production views simply to test the refactor.

**Exit gate:** storage/process and summary tests pass with isolated injected dependencies; corrupt state, low disk, failure, forced refresh, maintenance, nested readers, process death, and offline recovery remain compatible. A warm compatible job cannot parse raw CSV, open ZIPs, call network, or rebuild a summary unexpectedly.

### Phase 4 — Refactor analytical concepts without changing arithmetic

**Priority:** P1. **Dependency:** stable boundaries and exact-comparison harness.

Recommended order: ULCC loaders/analysis → monthly loaders/analysis/reporting → business-model measures/scoring → dataset builder → airports → matching and robustness. Move high-risk optimizer/regression code last, after the migration pattern is proven.

| Concept | Concrete work | Required behavioral checks |
| --- | --- | --- |
| ULCC | Separate standardization, source selection/aggregation, exit policies, and panel orchestration. | Directionality, terminal exits, pre/post thresholds, competitors, balanced grids, sample boundaries, fare coverage, and mean-of-chunk-means distance. |
| Monthly exits | Extract episode/continuation values and invariant checks; remove Any route/month keys; decouple reports from parsed CLI state. | Returning and censored episodes, marketing/operator attribution, competitor continuation, exact narratives and Excel sheets. |
| Business model | Split source measures from combination and scoring; make metric catalogs owned values; remove long repeated parameter threading. | All 20 metrics/six indices, first-position tie ranking, rounding, reversed measures, strict/partial coverage, operating/marketing punctuality, manual CBD completeness. |
| Dataset builder | Separate loading, crosswalk attribution, merging, exit labeling, categorization, diagnostics, and exports. Replace internal CLI re-entry. | Performed-flight allocation and cancelled-only scheduled fallback, conservation, one-coupon fares, merge uniqueness, 2025Q2 structural coverage, exit/return quarters, unclassified carriers. |
| Airports | Move reusable logic out of the 750-line script; share transport/parsing only where exact behavior agrees. | Stable AirportID join, code fallback/ambiguity, latest master selection, original header spellings, retrieval timestamp, strict failure after outputs are written. |
| Matching | Replace heterogeneous risk-set dictionaries with typed owned values; isolate feature construction, eligibility, optimization, and stack assembly. | Nine-quarter windows, pretreatment-only features, calipers, missing fare paths, global balance, reuse limits, infeasible matches, ordering/ties, weights and audit rows. |
| Robustness | Separate preparation, estimators, specification catalog, spillovers, and exports into role submodules. | Complete matched cells, omitted reference period, clustered inference, specification order, drop-event behavior, spillover anchor exclusion, exact coefficients/model state/figures. |

For every touched function, remove prohibited future imports/lambdas, replace truthiness with appropriate explicit checks, use guards to flatten nesting, and type repeated constrained values with PEP 695 aliases. Replace questionable annotations such as `str | pd.NA` with actual value types. Narrow `object` values before use; replacing Any with object alone does not establish type safety.

Keep vectorized pandas/NumPy calculations where they already express the operation well. Do not mechanically turn every DataFrame transformation into `map`, change groupby/sort order, rebatch source inputs, replace the solver, alter percentile definitions, or use tolerances to accept changed arithmetic. Move methodology prose to documentation as code comments/docstrings are removed.

**Exit gate:** exact concept-level outputs, established interfaces, custom-format behavior, and error behavior pass before advancing to the next concept. Suspected research bugs are recorded for separate work.

### Phase 5 — Install a real package and retain command compatibility

**Priority:** P1. **Dependency:** explicit paths/identity and established service boundaries.

- Move the maintained implementation into `src/airline_research/`; package `gathering/sources.json` as a resource. Read it on demand through resource APIs so installed wheels work.
- Preserve top-level scripts as thin entry points and existing `src.*` imports/module commands through explicitly tested compatibility shims. New console scripts may supplement existing commands.
- Keep shims limited to re-exports or boundary conversion; do not duplicate algorithms. Record remaining constructor/Namespace exceptions and any required deprecation decision.
- Verify installation in an isolated environment and execution outside the checkout with explicit project paths. Test source inventory loading, implementation fingerprints, default outputs, custom paths, and old module invocation.
- Audit empty `find_control_routes` files and public exports before deciding whether to remove the placeholder. Do not invent functionality for it.
- Update README structure/setup/examples and move methodology notes into durable docs. Preserve the existing ignored `planning/` evidence. This plan lives at the repository root so it is visible to version control; do not change ignore rules just to publish historical artifacts.

**Exit gate:** wheel/sdist contents are correct, packaged resources are present, test-support modules are absent from the wheel, and old/new import and command smoke tests succeed.

### Phase 6 — Complete test/tooling migration and release verification

**Priority:** P1. **Dependency:** all preceding application changes.

- Migrate remaining unittest arrangement to narrow pytest fixtures, named scenarios beside tests, `pytest.param(..., id=...)`, and frozen collaborator bundles. Put reusable support in the concept's `tests` package and register fixture plugins through conftest; keep actual tests top-level and exclude support from the wheel.
- Prefer fakes for source providers, clocks, repositories, and options. Keep real Parquet/filesystem/process integration tests; mocks are still appropriate for bounded failures in third-party resources when no meaningful fake can exercise the failure.
- Separate unit and integration suites. Use events/barriers and bounded waits, not timing guesses; always close partially consumed iterators and reap spawned workers.
- Add behavior tests where current top-level coverage is thin: monthly episodes, quarterly exit boundaries, score ties/coverage, airport resolution, CLI failures/streams, packaged resources, and installed-command paths. Reuse existing historical cases rather than duplicating assertions against implementation details.
- Use Hypothesis for header/identifier normalization, source-format/null round trips, route canonicalization, and numerical allocation invariants. Test fixed named regressions explicitly; keep stochastic statistical fixtures seeded and scenario-owned.
- Promote the needed exact-comparison tooling into a maintained location with clean imports and explicit entry points. Preserve archived scripts and references unchanged. Keep heavy portfolio jobs separate from ordinary pytest collection.
- Add CI using uv and the same documented lint/format/type/test commands, plus an isolated package smoke test. Keep offline integration distinct from optional live BTS acquisition checks.

**Exit gate:** all mandatory checks pass, full portfolio compatibility is demonstrated, protected-file/source verification passes, and every temporary compatibility exception is resolved or explicitly accepted as remaining debt. A passing reduced test suite is not completion.

## Verification matrix and acceptance criteria

After project configuration exists, every implementation change must run:

```bash
uv run ruff check
uv run ruff format --check
uv run ty check
uv run pytest
```

Fix findings instead of suppressing them. Search each diff for `lambda`, `@staticmethod`, `while True`, `__post_init__`, `object.__setattr__`, `ClassVar`, `from __future__`, `create_task(`, and added comments. Inspect manually for issues tools do not prove: mutable globals, hidden import-time I/O, Namespace escape, mutable contents of frozen objects, policy/exception structure, loop exits, nesting, and unjustified abstractions.

| Gate | When | Evidence |
| --- | --- | --- |
| Public API/CLI | Each boundary or packaging change | Same imports, signature/constructor behavior, parser flags/defaults/help, invocation paths, success/failure exit codes, and agreed stdout/stderr behavior. |
| Exact analytical comparison | Each affected concept; complete matrix at release | Frame values/order/index/dtypes/null kinds, arrays, diagnostics, scores, matching selections, regression state and all exports. No sorting away ordering changes or numerical tolerances. |
| Storage lifecycle | Every gathering/shared-I/O change | Retention/admission/budget, lock/process tests, crash publication, corruption, offline recovery, revision/settings/code/dependency invalidation, and custom-input fallback. |
| Environment migration | Before accepting Python/dependency updates | Same-source old/new environment comparisons with drift attributed and resolved; no blanket baseline regeneration. |
| Data/evidence preservation | Baseline and release; affected milestones | Permanent generations and protected manual/research files retain hashes/identities. References remain unchanged; operational scratch is isolated. |
| Export semantics | Concept and release comparisons | Recreate missing/edited exports, preserve unrelated files, compare CSV/text/JSON and workbook content, retain only previously established volatile metadata exemptions. |
| Performance | After gathering and at release | Separate first preparation from ordinary warm runs; record runtime, peak RSS, and disk. Warm jobs follow a full preparation portfolio without special pins, restored working sets, or forced cache bypasses. Investigate regressions against comparable current baselines; agree numerical budgets from measurements. |
| Distribution | Packaging and release | Isolated installed imports/commands, explicit external paths, source inventory resource, no accidental data/evidence/test-support inclusion. |

Use the Phase 6 matrix as the starting point: full/default and bounded ULCC, full monthly marketing/operator modes, spectrum modes/manual changes, airports, combined panel, matching sensitivities, robustness/spillovers, custom CSV/CSV.GZ/ZIP/Parquet, and failure cases. Preserve the distinction between reproducible historical invocations and artifacts whose lineage is unknown. Full-default ULCC operations extend through 2025Q4 while DB1B fare coverage ends at 2025Q2 under the current research definition.

## Work breakdown and completion record

Suggested review slices, in dependency order:

1. Baseline capture and compatibility decision register.
2. uv/tool configuration and test-discovery repair; separate interpreter compatibility report.
3. Shared values, policies/errors, and monthly CLI/use-case pilot.
4. Remaining CLI/options migrations and test fixtures.
5. Shared transport and gathering repository/lifecycle extraction, in small independently tested steps.
6. Analytical concept refactors in the order specified above, one concept per review.
7. Installed package/resources and legacy import/command adapters.
8. Remaining pytest support migration, maintained comparison harness, CI, and documentation.
9. Full compatibility, preservation, performance, and distribution verification; resolve remaining exceptions.

Maintain a completion record for each slice: affected interfaces, rules addressed, exact tests/comparisons run, observed failures, protected-file verification, remaining exceptions, and rollback route. Roll back source changes through the isolated refactor branch/checkpoint; do not roll back by deleting Parquet generations or rewriting research outputs. Retain the baseline environment until the final candidate has passed.

The final candidate's release record is in
[PYTHON_MIGRATION_RELEASE_GATES_20261019.md](PYTHON_MIGRATION_RELEASE_GATES_20261019.md).
Its final installed wheel passes the full analytical portfolio, the local
Python 3.11 CI equivalent, the saved interface contracts, and protected-file
verification. The recorded compatibility exceptions remain explicit. Hosted
Hosted GitHub CI remains unrun on this uncommitted tree. The user accepted
post-portfolio warm limits of 90 seconds for ULCC and 50 seconds for spectrum
at the default 256 MiB reader-view budget; both final measurements pass. The
user also accepted leaving the checkout's lost disposable reader views to
rebuild when needed. Protected files and permanent source generations match
the Phase 0 snapshot.
