# Clock migration validation and implementation handoff

Date: 2026-12-03, Europe/Warsaw. D1–D5 were explicitly approved before implementation. This record supersedes seconds-based reports for the current API. The [assessment](clock-migration-assessment.md) records the pre-edit inventory, source authority and decision gate; the [migration guide](clock-migration.md) documents the implemented contracts and host obligations.

## Source and environment

Memory baseline HEAD and final unchanged HEAD: `0c5ea51e91b0d747fed323db1d17ef592db62e5e`. The initial tree was clean. Implementation remains uncommitted in that checkout.

| Item | Observed value |
|---|---|
| Baseline 15 package-file fingerprint | bf1e01582bbeef368cb14a8b8ae49ec13a2d3f709db23755c9462a9684329527 |
| Final 15 package-file fingerprint | ebdbcfa341b444d5c6534493ffe4f826d61f22afe7c1b97a5b8604c78321c191 |
| Python | CPython 3.14.2, AMD64, MSC v.1944, standard GIL |
| OS | Windows-11-10.0.26300-SP0 |
| CPU | Intel Core Ultra 7 155U class; 14 logical CPUs (same host as baseline) |
| pytest / Ruff / mypy | 9.2.0 / 0.17.6 / 2.4.1 |
| build / setuptools / wheel | 1.6.1 / 84.2.1 / 0.48.0 |
| Clean environment pip | 25.3 |

Fingerprint recipe: sort the immediate package files, hash UTF-8 filename + NUL + LF-normalized bytes + NUL. The 54 non-documentation source/test/example/configuration/build files have combined fingerprint `6d54ffb405f3d017cd697ddafaf9a6d696412732674e322094440530f1888f76` using repository-relative paths with the same concatenation recipe. The final wheel's runtime bytes were independently compared with actual source. The weight.py and indexing.py implementations have no content diff; unneeded line-ending-only rewrites of unchanged files were restored.

Read-only dependencies retain their baseline HEAD/status inventories: FAR.clock f87843acf00283df5fdf8c0e79523a43021d7a6d; FAR.contracts 27abcaf9935b91015c11690a4ee84bb2046c0da5 with its pre-existing additive clock changes; FAR.core 4fc2dfd3bdf0ff1091c314f4dca45ddf1ddea37f; intellectual artifacts 6b9d85fead35ff7c039bc21134e4667ab35e4264 with its pre-existing untracked documents. Exact inventories are in dist/clock-migration-baseline/repositories.json. No dependency source, specification or unrelated repository was edited.

## Commands and actual test results

PowerShell commands run from FAR.memory-core. The local .venv lacked pytest, so the existing contracts development interpreter supplied tools without installation or modification in that repository.

```powershell
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONPATH=(Resolve-Path src).Path + [IO.Path]::PathSeparator + (Resolve-Path ../FAR.clock/src).Path + [IO.Path]::PathSeparator + (Resolve-Path ../FAR.contracts/src).Path
../FAR.contracts/.venv/Scripts/python -B -m pytest -q -p no:cacheprovider
$env:MYPYPATH=(Resolve-Path ../FAR.contracts/src).Path + [IO.Path]::PathSeparator + (Resolve-Path ../FAR.clock/src).Path
../FAR.contracts/.venv/Scripts/python -m mypy --no-incremental src examples --cache-dir dist/clock-migration-final/mypy
../FAR.contracts/.venv/Scripts/python -m ruff check src tests examples
../FAR.contracts/.venv/Scripts/python -m ruff format --check src tests examples
```

| Stage | Actual result |
|---|---|
| Independent pre-edit full baseline | 74 passed in 5.69 s |
| Baseline adapter conformance | 15 passed in 0.07 s |
| Baseline snapshot/audit-failure/concurrency subset | 18 passed in 0.16 s |
| First unit/API transition with old expectations | 56 passed, 18 failed; expected incompatibilities identified below |
| Migrated historical suite | 74 passed in 13.78 s |
| Expanded suite during development | 108 passed, 1 failed: the new validation test incorrectly expected optional SearchQuery.time_from=None to fail; corrected the test to retain None-as-absence |
| Final complete source suite | **127 passed in 13.17 s** |
| Strict source/example typing | Passed 17 files |
| Final Ruff lint/format | Passed; 45 Python files formatted |
| Installed-wheel complete suite | **127 passed in 13.44 s** |

The 18 transition failures concerned the removed callable-source/local Clock API and restoring context, v2 Clock metadata shape, old fractional temporal input/expectations, obsolete floating precision/overflow failures and an unprepared fresh timeline. They were resolved by approved D1–D5 migration, with original behavioral assertions retained or explicitly restated for the new contract. No failing assertion was replaced with approximate temporal comparison or removed to conceal a defect.

Intermediate Ruff checks identified import ordering, formatting and initial import-before-docstring mistakes in migration scaffolding; those were corrected. A documentation update first encountered Windows' default text-codec decoding error before writing anything; rerunning with UTF-8 mode succeeded. None of these failures required an architecture change.

## Coverage and historical guarantees

All 74 historical cases remain represented, including both independent/reference adapter profiles. New cases add 22 nanosecond/quantization checks, 30 shared-Clock/timeline/restore/metadata checks and one archived-code equivalence check.

| Behavior | Concrete evidence |
|---|---|
| Four types, immutable payloads/metadata and UUID preservation | Existing domain, writes, reads, snapshots and independent adapter suites |
| Half-open intervals, points, equal-time ties, gap inclusivity, late arrival, no historical rewiring | Existing topology/audit tests plus test_nanoseconds exact boundary/gap tests |
| One-ns separation at enormous absolute values | test_exact_ns_boundaries_and_huge_absolute_time uses origin=10**1000, adjacent 1 ns intervals, point overlap, time search and exact expiration |
| Final-batch weights, unique affects, shortest paths, direction handling, no TTL revocation | Unchanged weight implementation; existing all-pairs/history models, shortcut/removal regressions, batch permutations |
| D1 exact initial/retrieval grants | 12 parameter cases: weights 0.25, 1, 1.25, 1.5, smallest positive subnormal, 1e308; coefficients 1 and 10**400 ns |
| Aggregation before ceiling and order independence | Two 0.5 ns affective contributions grant exactly 1 ns across both permutations; existing 24-way mixed batch permutation test retained |
| Underflow and zero semantics | Smallest positive affect propagates 1 ns without floating underflow; zero retrieval changes neither deadline nor heap; existing zero-credit regression retained |
| No absolute float conversion | Production inspection: integer validation, sums/differences/comparisons and heap keys; Fraction used only for duration inputs/products; float/fSum remain for dimensionless quantities or operational cadence |
| Exact deadline/no resurrection | Retrieval 1 ns before deadline succeeds and reinforces; exactly-at-deadline retrieval fails; paused source jumps do not age Memory |
| Clock ownership | Actual AgentClock+ManualTimeSource and owner.view; read-only surface assertion; production has no far_clock import or lifecycle/restore calls |
| Timeline/provenance validation | Fresh Clock restored before Memory construction; UUID/time mismatch rejection; missing/wrong nonempty-store association; drift rejected before expiration |
| Memory-local failed restore | Malformed v1/v2, bad fields, store publication and guard-exit failures preserve graph/payload/config/queue; time mismatch does not consume previous expiration entries |
| New host contract | Test-only coordinator rewinds Clock before Memory restore and compensates after failure; successful retry restores exact bytes/IDs; production Core coordination remains unimplemented |
| F1: partial heap update | Original write/retrieval rollback assertions retained inside authoritative transaction; exact-deadline retry still checked |
| F2: failed joint replacement | Adapter publication-guard exit failure preserves Memory; external test host compensates Clock. No mutating context is passed through Memory |
| F3/F4: cleanup/index scheduling failure | Pending work/readiness and successful retry assertions retained |
| F5: interrupted worker stop/UUID reuse | Retiring worker handle, rejection until join and old/new publication ordering assertions retained |
| F6: invalid Clock sample | Actual source rejects invalid values before Memory expiration; separate invalid structural Clock test proves Memory validates before heap consumption |
| F7: zero-credit heap work | Existing no-redundant-entry assertion retained |
| F8: impossible snapshot history | Omitted provable zero-gap predecessor still rejected, with valid late history preserved |

Small ns historical fixtures intentionally expose quantization: initial 22.5 ns now grants 23 ns and 16.5 ns reinforced expiry becomes 17 ns. Float nextafter is replaced by one exact ns beyond the inclusive gap. Model deadline arithmetic applies ceiling without converting absolute deadlines to float. The obsolete float precision failure is now a successful +1 ns grant at a 10**1000 deadline followed by a real injected backend failure and rollback assertion. Huge-coefficient batch rollback is likewise injected at actual store publication.

No new graph/weight/TTL policy, permanent node type, cap, rewiring, similarity algorithm, sensor mapping or persistence backend was introduced.

## Independent seconds implementation oracle

The baseline was archived from the recorded Git revision, under Memory-local ignored storage:

```powershell
git archive --format=zip --output=dist/clock-migration-baseline/source.zip 0c5ea51e91b0d747fed323db1d17ef592db62e5e
Expand-Archive -LiteralPath dist/clock-migration-baseline/source.zip -DestinationPath dist/clock-migration-baseline/source -Force
$env:PYTHONPATH=(Resolve-Path dist/clock-migration-baseline/source/src).Path
../FAR.contracts/.venv/Scripts/python -B tests/equivalence_scenario.py seconds
```

The same public-history driver runs with 1-second baseline units or 10**9 ns units against different actual implementations. It covers four types, batches, retrieval reinforcement, affective propagation, late insertion, search membership, edges/weights/deadlines, snapshot round trip and expiration ordering. Values are chosen with exactly representable histories; UUIDs are normalized only through returned-ID labels.

A separate baseline-origin assertion verified import under the archived source directory and reconfirmed identical observations after driver formatting. tests/fixtures/seconds-baseline.json retains the actual old observations, source revision and LF-normalized driver SHA-256. test_equivalence.py compares the migrated history against that stored independent result. The migrated implementation is not its own reference. Expected sub-ns/precision differences are tested separately, rather than rewriting the old oracle to agree.

## Repeated concurrency and failure injection

Executed after migration:

```powershell
$auditResults = 1..10 | ForEach-Object {
    $auditOutput = & ../FAR.contracts/.venv/Scripts/python -B -m pytest -q -p no:cacheprovider tests/test_concurrency.py tests/test_failure_recovery.py tests/test_audit_failures.py tests/test_audit_boundaries.py tests/test_backend_contract.py tests/test_clock_integration.py
    if ($LASTEXITCODE -ne 0) { throw ($auditOutput -join [Environment]::NewLine) }
    $auditOutput[-1]
}
$auditResults | Set-Content dist/clock-migration-final/repeated-tests.txt
```

**10/10 passed, 75 cases each, 750 executions**, suite times 0.38–0.45 s. Barriers/events force retrieval/expiration ordering, pinned readers, staged write/export visibility, delayed scoring/encoding, interrupted worker stop and UUID reuse. Backend/source/submission failures exercise real publication/queue code. No deadlock occurred in tested schedules. This is finite empirical validation, not exhaustive concurrency proof.

## Packaging and installed-package validation

Commands:

```powershell
New-Item -ItemType Directory -Force dist/clock-migration-final/dependencies | Out-Null
Copy-Item -LiteralPath ../FAR.clock/build/audit-artifacts/far_clock-0.1.0.dev0-py3-none-any.whl,../FAR.clock/build/audit-artifacts/far_contracts-0.1.0.dev0-py3-none-any.whl -Destination dist/clock-migration-final/dependencies
../FAR.contracts/.venv/Scripts/python -m build --no-isolation --outdir dist/clock-migration-final
../FAR.contracts/.venv/Scripts/python -m venv dist/clock-migration-final/env
dist/clock-migration-final/env/Scripts/python -m pip install --no-index --find-links dist/clock-migration-final/dependencies dist/clock-migration-final/far_memory_core-0.1.0.dev0-py3-none-any.whl
dist/clock-migration-final/env/Scripts/python -m pip check
dist/clock-migration-final/env/Scripts/python -I -B -c "import far_memory_core, importlib.util; from far_contracts import Clock; assert far_memory_core.Clock is Clock; assert importlib.util.find_spec('far_clock') is None; print(far_memory_core.__file__)"
dist/clock-migration-final/env/Scripts/python -m pip install --no-index --find-links dist/clock-migration-final/dependencies far-clock==0.1.0.dev0
dist/clock-migration-final/env/Scripts/python -m pip check
dist/clock-migration-final/env/Scripts/python -I -B examples/smoke.py
dist/clock-migration-final/env/Scripts/python -I -B examples/custom_storage.py
dist/clock-migration-final/env/Scripts/python -I -B tests/run_installed.py (Resolve-Path ../FAR.contracts/.venv/Lib/site-packages).Path (Resolve-Path .).Path ([IO.Path]::GetFullPath('dist/clock-migration-final/installed-tests'))
```

Source distribution and wheel built successfully, with wheel built from generated sdist. Dependency wheels were copied read-only, not built in their repositories. Inspection compares every runtime Python member against the actual respective source, verifies py.typed, metadata and absence of tests/examples in wheels.

The fresh initial install contains Memory and contracts only (plus pip); Memory imports successfully with no concrete FAR.clock installed. Then FAR.clock is added for integration tests/examples. Both pip checks passed. Runtime metadata is exactly far-contracts==0.1.0.dev0; FAR.clock is only in the dev extra.

The installed runner uses -I, copies tests/examples/JSON fixtures, supplies an explicit empty pytest config to avoid the checkout's pythonpath setting, and verifies all three module origins under that environment's site-packages before/after testing. It appends the existing tooling site-packages only to borrow pytest and its dependencies, without processing editable-install .pth files. **127 installed tests passed in 13.44 s.** No checkout src directory supplied production imports.

Both installed CLI examples passed. The two current README Python examples and adapter composition example were extracted and executed with the installed package, with an explicit import-origin assertion. Historical seconds code blocks remain marked historical.

Final Memory wheel SHA-256: `5e3535b976b2938d25178d52c436dffd269941ec130610f1195bcd9fc28683ec`.
Clock wheel: `c553394444e59356c42e041926efa3eeb7a0bae7cc87f651d0c25b5f16f0278f`.
Contracts wheel: `74a33d94f3a7e0c0219b8c6e273be53a87900436c98482447f598de029cb18bf`.

After README code formatting, the final wheel was rebuilt, reinstalled and the complete isolated suite passed again (127 in 13.44 s). Both current documentation examples were re-executed. After the final validation-record update, the sdist alone was refreshed with `python -m build --sdist --no-isolation --outdir dist/clock-migration-final`; wheel runtime/README metadata did not change. JSON oracle fixtures are explicitly included by MANIFEST.in. Final source archive content and artifact hashes are checked in Memory-local dist/clock-migration-final logs. The CI workflow now obtains private dependencies, installs with dependency resolution, runs pip check and both installed examples. Hosted CI was not executed: matching private packages and the FAR_PYTHON_INDEX_URL secret must be supplied externally.

## Performance comparison

Same existing benchmark driver/workload and machine, three fresh processes for each of 96/384/1536 nodes before and after migration. Configuration and experience times were converted to preserve physical duration; workload remains seed 63917, 128-byte payloads, affects every eighth point after the first phase, batches of eight, four retrieval callers and 40 searches. Index outage/retry, snapshot round trip and full expiration assertions passed on every run.

```powershell
../FAR.contracts/.venv/Scripts/python -B examples/benchmark.py --size 96 --config examples/benchmark.toml
../FAR.contracts/.venv/Scripts/python -B examples/benchmark.py --size 384 --config examples/benchmark.toml
../FAR.contracts/.venv/Scripts/python -B examples/benchmark.py --size 1536 --config examples/benchmark.toml
```

Each command was executed in three separate processes per source state. Baseline JSON is in dist/clock-migration-baseline; migrated JSON is in dist/clock-migration-final. Table cells are medians of the per-process statistics, baseline → migrated.

| Nodes | Sensory nodes/s | Mixed nodes/s | Batch nodes/s | Expire ms | Export ms | Restore ms |
|---|---|---|---|---|---|---|
| 96 | 3995.3 → 4216.8 | 2413.7 → 3053.6 | 9945.9 → 5613.9 | 0.3950 → 0.4064 | 1.8233 → 1.2467 | 11.4032 → 10.5766 |
| 384 | 3166.8 → 3038.0 | 2686.6 → 2512.7 | 7295.7 → 5664.5 | 1.8391 → 2.2775 | 5.9570 → 4.8654 | 73.5316 → 80.6788 |
| 1536 | 2865.5 → 2661.1 | 2171.0 → 2034.4 | 3410.4 → 3624.6 | 7.9002 → 9.9985 | 28.5674 → 26.0507 | 984.9227 → 1091.9205 |

| Nodes | Concurrent retrieval p50/p95/p99 ms, baseline → migrated |
|---|---|
| 96 | 0.0199/0.0580/0.1726 → 0.0209/0.0632/0.1868 |
| 384 | 0.0281/0.0568/0.0943 → 0.0314/0.0729/0.1376 |
| 1536 | 0.1663/0.4939/0.6201 → 0.0944/0.1182/0.2427 |

Additional direct temporal candidate scan: tests/characterize_temporal.py runs actual reference-adapter queries on 1536 rows, 200 queries/process, three fresh processes for each archived-seconds/current-ns source. Query results are asserted. Commands use the corresponding source PYTHONPATH and `python -B tests/characterize_temporal.py seconds` or `... ns`. Per-process medians were 94.85/63.55/63.85 us (seconds) and 87.45/88.20/142.30 us (ns), giving a median of medians 63.85 → 88.20 us. These measurements include integer comparison/metadata representation changes and ordinary system noise; no new temporal index was introduced.

At 1536 nodes, restore is about 11% slower and full expiration about 27% slower in this sample. Small workloads show variable effects, including batch overhead. Rational TTL and stricter metadata validation add work; no unrelated optimization was made. These finite uncontrolled-load synthetic trials have no approved thresholds and establish neither a production capacity claim nor a statistically isolated causal attribution.

## Limits and unresolved integration responsibilities

- No newly unidentified architecture conflict or unapproved policy was required. D1–D5 and the owner's clarifications govern all public breaks.
- Only CPython 3.14.2/Windows 11 build 26300 was executed locally. Python 3.11/Linux hosted matrix execution remains UNVERIFIED.
- Native sleep/hibernation was never invoked. **WINDOWS SUSPEND COMPLIANCE — EMPIRICALLY UNVERIFIED**. Manual source tests establish deterministic logical behavior only.
- Memory guarantees its own transactional state. Core must supply a real quiescent barrier, corresponding Clock state, compensation on failure, and coordinated recovery with all other components. Test-host compensation is not full-agent atomicity.
- Store_timeline_id is an explicit trusted host declaration. The current storage ports have no independent durable provenance mechanism. Persistent backend/restart behavior remains outside scope.
- Python's integer-text resource guard remains unchanged. This host reports 4300 decimal digits, and a standard JSON serialization probe at 10**5000 raises ValueError. Arithmetic accepts arbitrary-size valid ints without a package cap; snapshot tests verify exact 10**1000-ns representation. No global interpreter policy was changed.
- Matching contracts/clock dev artifacts are available locally and verified, but their publication/version governance and private CI provisioning remain external. No remote build/deployment is claimed.
- Existing reference backend limitations (copy-on-write maps, temporal scans, quadratic snapshot history checks, stale heaps/backlogs and pinned generations) remain. No performance cap or automatic retention policy was added.

## Final readiness gate

PASS applies to the tested local implementation and declared ownership assumptions.

| Area | Verdict |
|---|---|
| Approved Memory architecture preservation | PASS |
| Integer nanosecond migration | PASS |
| Shared Clock contract compatibility | PASS |
| Clock ownership compliance | PASS |
| Temporal graph correctness | PASS in tested boundaries/histories |
| Weight calculation preservation | PASS; implementation unchanged |
| TTL semantics preservation | PASS with approved quantization |
| Quantization correctness | PASS |
| Snapshot compatibility | PASS v2-only; v1 atomically rejected |
| Restoration atomicity | PASS for Memory-local state under quiescent-host contract |
| Timeline identity correctness | PASS with explicit trusted store association |
| Storage adapter compatibility | PASS both reference/independent profiles |
| Concurrency validation | PASS in tested repeated schedules |
| Historical regression coverage | PASS; 74 cases retained/migrated |
| Packaging validation | PASS local sdist/wheel/install; hosted CI UNVERIFIED |
| Controlled local Clock integration | PASS using actual Clock/manual source |
| FAR.core integration | DEFERRED; repository unchanged |
| Full-agent coordinated restoration | DEFERRED; not implemented or validated |
| Production readiness | NOT ASSESSED |

Overall controlled integration verdict: **READY WITH EXPLICIT LIMITATIONS**.

Basis: exact approved temporal/ownership contracts, historical regressions, independent archived-code equivalence, real Clock tests, finite repeated failure/concurrency schedules and isolated wheel validation pass. This does not claim production, physical suspend or full-agent recovery readiness.

## Final repository status and handoff

Only FAR.memory-core is modified. Changes cover runtime temporal contracts/TTL/snapshots/ownership, typed storage/query signatures, configuration/examples, tests/oracle fixtures, packaging/CI and documentation. Existing audit/history documents retain their previous evidence with a current-migration banner. Baseline had no user source changes to overwrite. No commit or push occurred.

Ignored dist/clock-migration-baseline contains the archived oracle, original benchmark results and initial inventories. dist/clock-migration-final contains copied dependency wheels, final artifacts, clean env, copied installed tests, benchmark/repetition records and artifact verification. Exact final porcelain status and source identity are retained there. The documented Git revision plus fingerprints identify the uncommitted implementation; a Git commit of these changes is left to the owner.
