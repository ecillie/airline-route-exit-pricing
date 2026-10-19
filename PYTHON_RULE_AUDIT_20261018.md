# Python rule audit checkpoint

This checkpoint covers the maintained `src/airline_research` package and top-level
application tests on October 18, 2026. It is an inventory of remaining work,
not a claim of complete compliance.

## Verified this round

- Ruff lint and formatting and ty pass. The full suite passes 192 tests on
  Python 3.11.5 and Python 3.14.8. Two Hypothesis properties now cover BTS
  header normalization and undirected airport-pair symmetry.
- The maintained package and tests contain no future imports, lambdas, static
  methods, `while True`, `__post_init__`, `object.__setattr__`, `ClassVar`, or
  unstructured `create_task` calls.
- Both gathering view and summary manifest readers now validate parts with a
  short-circuiting `all(...)` check. The managed 2021Q1 airport case still
  matches its preserved CSV after rebasing the isolated source path. The
  rebuilt wheel was installed under both Python versions, and its 3.14 managed
  airport command matches the same reference.
- All 83 protected research-file hashes match the Phase 0 snapshot. Among
  5,679 source-store records, only the previously recorded operational
  `data/parquet/operations.json` differs.

## Remaining decisions and work

1. Six public frozen dataclasses retain positional constructors: `ExitRules`,
   `MatchSettings`, `EventStudySettings`, `MetricSpec`, `ScoreResults`, and
   `DownloadSpec`. Making them keyword-only would break saved constructor
   contracts. Resolve by a versioned public API change or an explicitly
   accepted compatibility exception.
2. The maintained package has 18 `argparse.Namespace` mentions. Some convert
   parser results immediately; others are legacy callable signatures in
   loading, downloading, reporting, and business-model entry points. Audit
   callers and remove the latter only after deciding their public API policy.
   `gather_data.main(argv=None)` also retains its historical unannotated
   signature for the saved contract.
3. Three functions still return inside loops: the monthly and business-model
   download retry loops, and `GenerationStore.validate` (four returns in its
   member loop). Their failure timing and publication behavior need an
   equivalent flat structure before changing them.
4. The shared gathering lease uses a module-level thread-local record so
   nested calls retain ownership. Its lifecycle and the legacy import finder
   remain explicit structural exceptions to review.
5. Four test modules still use `unittest.mock` or `patch`. Review those uses
   against the fake-over-mock rule. Extend Hypothesis coverage to source-format
   round trips and numerical allocation invariants where the property is
   independent of the implementation.
6. Re-run the full analytical portfolio on the current cache-reader code
   identity before release. The recorded full replay and broad installed-wheel
   runs preceded this round's two manifest-reader edits; current-code
   verification covers the targeted storage tests, both full pytest suites,
   and the bounded managed-airport case. Complete final performance and
   preservation gates afterward.

The unresolved API decisions and final portfolio verification keep the
planning estimate at **2–4 focused workdays**.

## Current migration continuation

- The two download retry loops now leave through a single loop exit. Generation
  member validation short-circuits through `all(...)` while retaining member
  order and the existing failure result. Ruff, formatting, ty, and 193 tests
  pass on Python 3.14.8. The 3.11 suite passed 192 tests before the new source
  format property was added.
- The public interface verifier compares the recorded dataclass flags as
  values. Python 3.14 prints additional flags in its dataclass representation;
  constructor signatures and match arguments remain exact. The verifier now
  passes all 155 signatures, six constructors, seven exports, and seven parser
  contracts on Python 3.14.8.
- The six positional frozen constructors and legacy `argparse.Namespace`
  entry points are deliberate compatibility exceptions. Their saved public
  contracts are preserved. Internal use cases continue to receive typed
  options. The lease thread-local and legacy import finder also remain to
  preserve nested lease ownership and old `src.*` imports.
- The four mock-using test modules were reviewed. Their patches isolate network
  access, disk-capacity failures, raw CSV reparsing, and injected producer or
  serialization failures. Collaborator behavior elsewhere uses fakes and real
  filesystem integration. A Hypothesis property now checks identical integer
  rows across CSV, gzip CSV, ZIP CSV, and Parquet readers.
- The current package was copied under an isolated `/private/tmp` root for a
  full analytical replay. A fresh Python 3.14 wheel was built and installed;
  canonical and legacy imports, packaged source inventory, and legacy final
  panel help work outside the checkout. Final replay, performance, and complete
  installed workflow comparisons remain open.

## October 19 continuation

- The interrupted current-code full-default ULCC warm run finished successfully
  in the isolated replay root. Its four exports match the preserved Phase 6
  SHA-256 hashes byte for byte. `/usr/bin/time -l` recorded 53.95 seconds wall
  time and 1,700,184,064 bytes maximum resident set size. The isolated source
  store occupies 2.1 GiB; the warm output directory occupies 103 MiB.
- Python 3.14.8 Ruff lint, Ruff formatting, ty, and the public interface verifier
  pass on the current checkout. The full pytest suite passes 193 tests in
  73.16 seconds. The verifier checks 155 signatures, six constructors, seven
  exports, and seven parser contracts.
- The Phase 0 preservation verifier checked 5,866 records. Its 83 protected
  files and frozen source snapshot are unchanged. Its source-code changes are
  the expected migration edits; among source-store records, only the previously
  identified `data/parquet/operations.json` telemetry differs.
- The current wheel still hashes to
  `ce558572e521d7866f01bd823895408050e1a65a5ead774b2cfbf54b1e712a31`.
  Its full monthly marketing workflow completed from outside the checkout in
  the isolated replay root: 343 episodes, exact text SHA-256
  `1e4422eb9e89303e2910d077de1d5d747f7a737a9d1cd3fc1d667efc02e5f37c`,
  and identical workbook package members except the established
  `docProps/core.xml` timestamp. The remaining current-code portfolio, broader
  installed workflows, and final preservation and performance matrix remain
  open.
- The same installed Python 3.14 wheel completed the full business-model raw
  build and prepared-metric strict scoring from the isolated root. It scored
  302 carrier-years and 68 carriers; all 17 recorded exports match their
  preserved SHA-256 hashes and byte counts.
- The installed wheel also completed the full matching matrix against the
  current-code ULCC panel. Primary, caliper, independent, three-control,
  five-control, reuse-two, and unlimited-reuse cases succeeded; the invalid
  event-window case raised the exact recorded `ValueError`. All 42 exports
  match the preserved SHA-256 hashes and byte counts.
- The installed wheel completed the downstream robustness and spillover matrix
  using those fresh matching outputs. Forty-one analytical and image exports
  match the preserved hashes and byte counts exactly. All eight run manifests
  match as structured JSON after rebasing only their output-directory prefix.
- The installed wheel also passed all twelve custom-input invocations across
  CSV, gzip CSV, ZIP, and Parquet. Twenty-four non-workbook exports match exact
  hashes and sizes; eight workbooks differ only in the established core
  timestamp member. All ten recorded invalid-input cases retain their exact
  exception modules, classes, and messages.
- The four bounded monthly modes pass from the installed wheel: changed
  marketing, operator, all service classes, and the empty result. Each text
  export matches the preserved hash; each workbook has the same package
  members with only the established core timestamp difference.
- The full-period operator mode also passes from the installed wheel: 437
  episodes, exact text hash
  `f89a2ba5b0c1c6a6ae26b926a61bab87a5ac4ea3ce03f815c2d9e7ccb6a38c69`,
  and the same workbook members except the established core timestamp.
- Full-default and historical-rule ULCC runs from the installed wheel match
  all eight recorded export hashes and sizes. The bounded ULCC run produced
  80 exits and a 247,535-row panel; its four-export directory is byte-for-byte
  identical to the preserved Phase 6 directory.
- The edited-CBD bounded business-model build and strict rescore also pass
  from the installed wheel. Their 17-export directory is byte-for-byte
  identical to the preserved Phase 6 directory.
- The installed wheel's full airport case scanned 130,194,862 rows from 23
  inputs and produced 1,815 airport rows; its strict single-file case scanned
  3,139,631 rows and produced 429. Both CSVs match every field in the preserved
  exports after rebasing only `source_files`; all non-path diagnostics match.
- The installed wheel's full combined panel completed with a 92,641-row,
  54-column merged frame. Its five diagnostics exports match exact hashes and
  byte counts; its workbook package members match except the established core
  timestamp.

## Performance correction in the final wheel

- A post-portfolio warm ULCC run matched its four reference exports in 53.30
  seconds with 1,641,725,952 bytes peak RSS. The isolated cache occupied
  2,219,288 KiB before this warm check and stayed within its 268,435,456-byte
  view budget. The saved earlier warm ULCC run took 53.95 seconds and peaked
  at 1,700,184,064 bytes. The Phase 6 warm median was 61.62 seconds.
- The old installed wheel repeated full business-model scoring in 127.03 and
  128.60 seconds, despite exact exports. Stage timing attributed 94.48 seconds
  to On-Time loading. Its store report had no `spectrum.ontime` summaries.
  The typed options passed `OnTimeCarrierBasis` (a `StrEnum`) into a builder
  that expects a plain string. The summary-key serializer rejects the enum,
  causing an uncached fallback for each managed On-Time file.
- `business_model/use_cases.py` now passes the enum's `.value` at that boundary.
  The existing use-case test asserts the builder receives a plain string.
  Ruff, formatting, ty, all 193 tests, and the exact public interface verifier
  pass after this change.
- The newly built wheel hashes to
  `602a1d20888d2850d11a14fd54ff4d0f26407b0987a002f45b1b10762a5697bc`.
  Compared with the earlier installed wheel, its changed code members are the
  two retry loops, generation-store validation, and this business-model
  boundary correction. It is installed in the stable Python 3.14 environment;
  canonical and legacy imports resolve from site-packages. Its full business-
  model preparation produced exact exports in 555.44 seconds with 1,312,538,624
  bytes peak RSS. The fresh warm run also produced exact exports in 28.07
  seconds with 1,206,501,376 bytes peak RSS. All 60 On-Time summaries now
  publish; On-Time loading falls below one second on a warm run. T-100 and four
  auxiliary loaders account for most of the remaining warm time. This is a
  material improvement over the previous 128-second uncached behavior, though
  still above the historical Phase 6 6.35-second warm median.
- The final wheel's full-default ULCC preparation produced byte-identical
  exports in 1,435.89 seconds with 1,552,564,224 bytes peak RSS. A fresh
  immediate warm run also matched the four exports in 34.06 seconds with
  1,725,202,432 bytes peak RSS.

## Final installed-wheel replay and release check

- The final wheel completed the full replay portfolio from outside the checkout.
  Full and bounded ULCC, historical exit rules, full and edited-CBD business-
  model scoring, full strict scoring with the recorded five-decimal setting,
  full marketing/operator monthly exits, all four bounded monthly modes, seven
  matching sensitivities, robustness/spillovers, all twelve custom input cases,
  and all ten invalid-input contracts match their saved Phase 6 references.
  Numerical exports are exact; workbook differences are confined to the saved
  `docProps/core.xml` timestamp exemption, while eight robustness manifests
  need only their output-directory prefix rebased.
- Full airport replay scanned 130,194,862 rows from 23 inputs, producing 1,815
  locations; the strict single-file run scanned 3,139,631 rows and produced 429.
  Every CSV field matches after rebasing only `source_files`; non-path
  diagnostics match. The final combined panel has 92,641 rows and 54 columns;
  five diagnostics exports match exact hashes and sizes and its workbook
  differs only in the core timestamp.
- The local Python 3.11 CI equivalent passes locked installation, Ruff lint
  and formatting, ty, 193 pytest cases, and the saved interface verifier.
  Installed Python 3.11 and 3.14 smoke checks pass canonical and legacy
  imports, packaged inventory, command help, and read-only storage reporting.
  Hosted GitHub CI has not run on the uncommitted tree.
- The post-portfolio 256 MiB store reports 1,989,766,743 current source bytes,
  267,487,853 reader-view bytes, and zero temporary/unclassified bytes. Its
  offline checksum verification passes. The Phase 0 verifier checked 5,866
  records: 83 protected files and the frozen source snapshot were unchanged;
  only expected migration source edits and the previously identified
  `data/parquet/operations.json` telemetry differ.
- Post-portfolio warm ULCC measured 79.52 seconds and then 52.95 seconds;
  both outputs match exactly. Warm spectrum measured 45.09 seconds and then
  25.84 seconds; Python 3.11 took 27.37 seconds. Profiling attributes 16.78
  of 41.39 profiled seconds to 25 view-trimming scans while multiple wheel
  code identities occupy nearly all of the 256 MiB view budget. A diagnostic
  512 MiB budget reduced repeated warm spectrum to 10.23 seconds. The isolated
  store was restored to 256 MiB. The user accepted post-portfolio warm limits
  of 90 seconds for ULCC and 50 seconds for spectrum at the 256 MiB budget;
  both measured runs for each job pass.
- Maintained replay entry points now check saved hash/size manifests and the
  recorded CSV path-field, JSON output-prefix, and workbook timestamp
  exemptions. The artifact checker passed both airport cases, the combined
  and monthly workbooks, and all eight robustness manifests from the final
  installed-wheel output.

## Checkout cache incident and test isolation

- A later Python 3.11 test run used the same temporary venv that had been
  switched from the editable checkout to the installed wheel for smoke checks.
  Checkout tests monkeypatched checkout modules while installed-wheel modules
  still used checkout defaults. Fifty-five tests failed, 134 passed, and four
  errored; a zero-budget test path evicted 3,245 Phase 0 reader-view records
  from the checkout and changed `data/parquet/policy.json`. This was an
  isolation mistake in verification, not an analytical result change.
- The baseline `policy.json` was restored exactly (SHA-256
  `ba05a3f6246ba3f6c5fc826bcc37be6a3ad613b8c0063b6012e68dac82535059`).
  The missing views are rebuildable and were left missing to honor the request
  that analytical cache work remain under `/private/tmp`. The final Phase 0
  verifier reports only 51 expected source edits, those 3,245 missing views,
  and the existing `operations.json` telemetry difference. No protected file
  or permanent source-generation member changed. Offline checksum verification
  passes for all 164 current sources and 1,989,766,743 source bytes.
- `tests/conftest.py` now aborts checkout pytest startup if the imported
  `airline_research` package comes from an installed wheel. The wheel-installed
  negative check stopped before collection. After `uv sync --locked` restored
  the editable Python 3.11 environment, both Python 3.11 and 3.14 passed all
  193 tests. The checkout storage report still shows the baseline 256 MiB policy,
  zero views, and zero staging after these runs. The user accepted leaving the
  disposable reader views to rebuild when needed.
