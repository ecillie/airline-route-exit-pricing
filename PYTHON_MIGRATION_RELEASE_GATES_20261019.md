# Python migration release gate record

Status: local release gates passed, October 19, 2026. The accepted post-portfolio
warm limits are 90 seconds for ULCC and 50 seconds for spectrum at the default
256 MiB reader-view budget; both measured runs pass. The checkout's rebuildable
reader views no longer match the Phase 0 broad snapshot after a failed test run
used an installed wheel in the test venv. The user accepted leaving those
disposable views to rebuild when needed. Hosted GitHub CI remains unrun on this
uncommitted tree.
This record tracks the final Python 3.14 wheel built from the current checkout.

## Candidate identity

- Wheel: `/private/tmp/airline-fixed-wheel-20261019/airline_research-0.1.0-py3-none-any.whl`
- SHA-256: `602a1d20888d2850d11a14fd54ff4d0f26407b0987a002f45b1b10762a5697bc`
- Installed environment: `/private/tmp/airline-current-wheel-venv`
- Isolated replay root: `/private/tmp/airline-research-full-replay-20261018`
- Relative to the prior wheel, changed code members are the two retry-loop
  corrections, generation-member validation, and the plain-string On-Time
  carrier-basis correction. The wheel member inventory is otherwise identical.
- Rebuilding the current tree after documentation and replay-checker edits
  produced the same wheel SHA-256 byte for byte.
- A final `uv build` produced both the source distribution and a wheel from it;
  that wheel again had the same SHA-256.

## Gates checked on the current checkout

| Gate | Result | Evidence |
| --- | --- | --- |
| Ruff lint and format | Pass | `uv run --no-sync --python 3.14.8 ruff check .` and `ruff format --check .`; 223 maintained files formatted. |
| Type checking | Pass | `uv run --no-sync --python 3.14.8 ty check`. |
| Application tests | Pass | 193 passed in 18.29 seconds after the final source edit. |
| Public interfaces | Pass | 155 signatures, six positional constructors, seven exports, seven parser contracts exact. |
| Mechanical Python rules | Pass | No prohibited future imports, lambdas, static methods, `while True`, post-init mutation, `ClassVar`, or unstructured task creation in maintained package and tests. |
| Structural compatibility | Explicit exceptions | Six positional constructors, legacy `argparse.Namespace` entry points, the gathering lease's thread-local state, and the legacy import finder remain for established compatibility. |
| Checkout test isolation | Pass after repair | `tests/conftest.py` now refuses to start checkout tests when `airline_research` resolves to an installed wheel. The negative startup check exited before collection; editable Python 3.11 and 3.14 each passed all 193 tests. |

## Exact analytical checks on the final installed wheel

All cases below execute from the isolated root using the wheel installed in
site-packages. Saved Phase 6 exports are the comparison reference. No numerical
tolerances or row sorting are used.

| Case | Result |
| --- | --- |
| Full/default and historical-rule ULCC | Eight exports byte identical; default panel has 745,899 rows and 87 exit events. |
| Bounded ULCC | Four-export directory byte identical; 247,535 panel rows and 80 exits. |
| Full business-model scoring | Nine built exports byte identical; 302 carrier-years and 68 carriers. |
| Full business-model strict rescore | Eight exports byte identical using the recorded five-decimal percentile setting. |
| Edited-CBD business-model scoring and strict rescore | Seventeen-export directory byte identical. |
| Full monthly marketing and operator | Text hashes exact; workbook members exact except the established `docProps/core.xml` timestamp. |
| Four bounded monthly modes | Four text hashes exact; workbook members exact except the established core timestamp. |
| Matching matrix | Seven successful sensitivities, expected invalid-window `ValueError`, and 42 exact export hashes and byte counts. |
| Robustness and spillovers | Forty-one analytical/image files byte identical; eight manifests exact after rebasing only their output-directory prefix. |
| Custom CSV, gzip CSV, ZIP, and Parquet | Twelve commands passed; 24 non-workbook exports exact and eight workbooks differ only in the established core timestamp. |
| Invalid inputs | All ten exception modules, classes, and messages exact. |
| Airports | Full and strict single-file cases match every CSV field after rebasing only `source_files`; non-path diagnostics exact. The cases contain 1,815 and 429 airports. |
| Full combined panel | Five diagnostics exports byte identical; the 92,641-row, 54-column workbook differs only in the established `docProps/core.xml` timestamp. |

## Performance and storage

| Full default case | First preparation | Immediate warm | Phase 6 observation |
| --- | ---: | ---: | ---: |
| ULCC | 1,435.89 s; 1.55 GB peak RSS | 34.06 s; 1.73 GB peak RSS | 1,093.33 s preparation; 61.62 s warm median |
| Business-model spectrum | 555.44 s; 1.31 GB peak RSS | 28.07 s; 1.21 GB peak RSS | 368.84 s preparation; 6.35 s warm median |

The prior wheel repeatedly took about 128 seconds for full spectrum scoring
because a `StrEnum` at the use-case boundary prevented managed On-Time summaries
from being keyed. The final wheel publishes all 60 On-Time summaries and loads
them in under one second on a warm run. Post-portfolio spectrum measurements
were 45.09 seconds/1.12 GB RSS, then 25.84 seconds/1.32 GB RSS. The equivalent
Python 3.11 run took 27.37 seconds. Post-portfolio ULCC measurements were
79.52 seconds/1.61 GB RSS, then 52.95 seconds/1.85 GB RSS. All repeated exports
remained byte identical.

Profiling the 256 MiB store after old and final wheel portfolio runs attributes
16.78 of 41.39 profiled seconds to 25 reader-view trim scans. The store was
267,487,853 bytes, just under its 268,435,456-byte budget; retained summaries
from multiple code identities occupy most of it. A diagnostic increase to
512 MiB reduced repeated warm spectrum time to 10.23 seconds. The isolated
store was restored to 256 MiB afterward, with five rebuildable views evicted.
The Phase 6 spectrum warm median of 6.35 seconds was measured with a different
view working set, so its direct comparison with the post-portfolio store has
a cache-capacity confounder. The user accepted 90-second ULCC and 50-second
spectrum post-portfolio warm limits at the default 256 MiB budget. Both
post-portfolio measurements for each job meet those limits.

The final wheel's offline storage report verified all source checksums. Current
source generations occupy 1,989,766,743 bytes; reader views occupy 267,487,853
bytes; temporary and unclassified bytes are zero. The store retains every source
generation and reports 10,031,099,904 bytes available above the 5 GiB reserve
after the diagnostic budget was restored.

## Preservation and distribution

The final Phase 0 verification checked 5,866 records. All 83 protected files
and every permanent source-generation record remain unchanged. The changed
records are 51 expected migration source edits, 3,245 missing rebuildable
reader-view files, and `data/parquet/operations.json` telemetry. The view loss
occurred when a failed Python 3.11 test run used the installed wheel while its
test monkeypatches targeted checkout modules; a zero-budget test path then
evicted the checkout views. The test venv was restored to the locked editable
installation, and the checkout's 256 MiB `policy.json` was restored byte for
byte to its Phase 0 hash. The missing views were not recreated because they are
disposable and analytical cache work is confined to `/private/tmp`. The
checkout's offline storage report verifies all 164 current sources, with
1,989,766,743 bytes of valid source generations, zero reader views, and zero
temporary or unclassified bytes. The final wheel imports canonical `airline_research`
and legacy `src` from site-packages. Its `gathering/sources.json` inventory is
present and test, planning, and data directories are absent from the payload.
The installed Python 3.11 and 3.14 smoke checks cover canonical and legacy
imports, source inventory, airport/gathering help, the legacy final-panel module,
and a read-only gathering storage report. The local Python 3.11 equivalent of
the CI checks passed Ruff lint and formatting, ty, the saved interface verifier,
and all 193 pytest cases. Hosted GitHub CI has not run on this uncommitted tree.
The Python 3.11 suite was rerun after restoring its locked editable checkout
installation from the separate installed-wheel smoke environment; all 193 tests
passed in 21.90 seconds. The replay checkers also passed under Python 3.11.
`verify_replay_exports.py` provides a maintained hash-and-size checker for the
saved replay manifests. `verify_replay_artifacts.py` compares ordered CSV rows,
structured JSON, and workbook package members, with explicit path-field and
timestamp exemptions. It passed both airport cases, the combined and monthly
workbooks, and all eight robustness manifests against the replay outputs.
