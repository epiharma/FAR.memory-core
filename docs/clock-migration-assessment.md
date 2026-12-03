# Shared Clock migration assessment — decision gate

Date: 2026-12-03 (Europe/Warsaw). Scope completed: task Phases 1 and 2. **Decision gate CLOSED: D1–D5 were explicitly approved by the owner on 2026-12-03.** Baseline sections preserve the pre-implementation assessment.

The task explicitly says: “Complete the baseline assessment and present concrete recommendations for all unresolved decisions together” and “Continue only after explicit approval.” At the Phase 1–2 checkpoint, no production code, existing tests, configuration or authoritative specification had been edited. Implementation proceeded only after the subsequent explicit authorization.

## Authority and source identity

- [FAR Memory Design Revision 3](../../FAR.intellectual-artifacts/FAR.memory-core/docs/design/FAR-memory-design.md), 2026-11-30, SHA-256 `8ec0761a47c3dc0f7fb27591ad1ebc1b995c621087568eb7305862f52917499b`. The DESIGN-019-2 copy has the same hash. Earlier design copies are not the baseline.
- [DESIGN-24 Clock Revision 1](../../FAR.intellectual-artifacts/FAR.core/docs/design/DESIGN-24-FAR-clock-design.md), SHA-256 `80c027379c4a8ca6d210640ec7cc29b5f5f441c7f7b60ac54ca20bb0ba1bcb79`. CLK-02 supersedes seconds representation; CLK-01/05/07/15 assign lifecycle and coordinated restoration to the host/Core. Unrelated Memory requirements remain authoritative.
- Reviewed Memory [audit](architecture-audit.md), [validation](validation.md), [implementation report](implementation.md), [adapter guide](storage-adapters.md), conformance suite and benchmark methodology.
- Reviewed actual Clock/contracts source, exports and [Clock audit](../../FAR.clock/docs/architecture-audit.md) and [validation](../../FAR.clock/docs/validation.md). Their older references to Memory compatibility are confirmed against current code.
- No applicable AGENTS.md was found. Existing conventions: src layout, Python >=3.11, immutable dataclasses, structural storage ports, strict mypy, Ruff, pytest and an external independent example adapter.

| Repository | HEAD at assessment | Initial working tree |
|---|---|---|
| FAR.memory-core | 0c5ea51e91b0d747fed323db1d17ef592db62e5e | Clean |
| FAR.clock | f87843acf00283df5fdf8c0e79523a43021d7a6d | Clean, read-only |
| FAR.contracts | 27abcaf9935b91015c11690a4ee84bb2046c0da5 | Pre-existing modified README.md, pyproject.toml, src/far_contracts/__init__.py; untracked src/far_contracts/clock.py and tests/test_clock.py |
| FAR.core | 4fc2dfd3bdf0ff1091c314f4dca45ddf1ddea37f | Clean, read-only |
| FAR.intellectual-artifacts | 6b9d85fead35ff7c039bc21134e4667ab35e4264 | Existing untracked design documents/canvas and FAR.memory-core/; preserved read-only |

Exact dependency status inventories are retained in ignored dist/clock-migration-baseline/repositories.json. Memory's 15 immediate package files have fingerprint `bf1e01582bbeef368cb14a8b8ae49ec13a2d3f709db23755c9462a9684329527`, matching the preceding adapter handoff. Recipe: sorted filenames, UTF-8 filename + NUL + LF-normalized file bytes + NUL, then SHA-256. The Git commit preserves the exact pre-migration implementation, tests, harness and configuration.

## Independently executed baseline

Environment: CPython 3.14.2 AMD64, Windows 11 build 26300. Tools: pytest 9.2.0, Ruff 0.17.6, mypy 2.4.1, build 1.6.1, setuptools 84.2.1, wheel 0.48.0. No Python 3.11 execution or hosted CI result is claimed.

The Memory-local .venv interpreter exists but has no pytest. Its first test invocation failed with “No module named pytest.” Reused the existing FAR.contracts development interpreter as tooling without installing or editing a dependency repository.

Commands executed from FAR.memory-core:

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
../FAR.contracts/.venv/Scripts/python -B -m pytest -q -p no:cacheprovider
../FAR.contracts/.venv/Scripts/python -B -m pytest -q -p no:cacheprovider tests/test_backend_contract.py
../FAR.contracts/.venv/Scripts/python -B -m pytest -q -p no:cacheprovider tests/test_snapshot.py tests/test_audit_failures.py tests/test_concurrency.py
$env:PYTHONPATH=(Resolve-Path src).Path
../FAR.contracts/.venv/Scripts/python -B examples/smoke.py
../FAR.contracts/.venv/Scripts/python -B examples/custom_storage.py
../FAR.contracts/.venv/Scripts/python -m mypy --no-incremental src examples --cache-dir dist/clock-migration-baseline/mypy
../FAR.contracts/.venv/Scripts/python -m ruff check src tests examples
../FAR.contracts/.venv/Scripts/python -m ruff format --check src tests examples
```

| Check | Actual result |
|---|---|
| Complete existing suite | **74 passed in 5.69 s** |
| Storage conformance | **15 passed in 0.07 s**, seven tests per reference/independent backend and independent composition |
| Snapshot / audit failures / concurrency subset | **18 passed in 0.16 s** |
| Public smoke | Passed six operations, snapshot restore and exact expiration |
| Independent adapter example | Passed graph/payload/index/transaction composition and replacement |
| Strict baseline mypy | Passed 17 source/example files |
| Baseline Ruff | Lint passed; 38 Python files already formatted |

Snapshot round trips currently preserve IDs, payloads, edges and deadlines, rebuild derived structures, support between-run config overrides, and reject malformed snapshots with rollback. Those assertions passed in the current suite and benchmark. This verifies the old restoration contract, not the proposed replacement contract.

### Observable incompatibilities

An ignored, reproducible probe at dist/clock-migration-baseline/compatibility_probe.py uses the **actual** FAR.clock AgentClock, ManualTimeSource and owner.view with unchanged Memory. Its PYTHONPATH explicitly includes the three sibling src directories.

1. With the old coefficient 10 (documented seconds), a zero-intensity Pain has expires_at=10.0. Advancing ManualTimeSource by 10 ns makes it expire. Direct injection therefore causes a factor-of-1,000,000,000 retention unit error.
2. Offline Memory.restore_snapshot invokes `self._clock.restoring(...)` and raises AttributeError because the actual read-only view has no such member. The failed replacement retains the preceding Memory state and does not change Clock.

These are expected migration incompatibilities. They were not “fixed” before the decision gate. An old report's phrase “shared clock” refers to the previous Memory-defined protocol, not integration with the new shared contract.

## Complete temporal migration inventory

Paths are under src/far_memory_core unless otherwise stated. Unchanged source line references identify the baseline.

| Surface / evidence | Current representation and behavior | Required migration or preservation |
|---|---|---|
| domain.py:60–70,87–125 | Four experience classes inherit float-annotated started_at/ended_at. Validation accepts finite int or float and rejects reversed bounds. Integers can remain integers because validation does not normalize the stored inputs. | AgentTimestamp fields and explicit integer validation for sensory, Action, Pain and Bliss. Keep half-open intervals, points, late arrivals and all four types. No new rule requiring experience end <= current Clock time. |
| domain.py:131–140 | NodeMetadata start/end/created/expires are float-annotated. Weight is float. | All four temporal fields become AgentTimestamp. Keep names and immutable metadata; weight remains float. |
| domain.py:12–27 | number() converts to float and isfinite may overflow on enormous ints. integer() rejects bool and enforces a lower bound. | Do not route logical ints through number/isfinite/float. Retain float validation for dimensionless/operational quantities. Numeric policy requires D5. |
| clock.py:12–51; __init__.py exports | Local now()->float plus restoring(float) context, Memory-exported AgentClock with resume/pause and independent elapsed/anchor state. | Consume actual far_contracts.Clock/AgentTimestamp/AgentDuration. Remove local authoritative implementation only with explicit public API approval. No controller, concrete source or private-owner dependency in production Memory. |
| config.py:9–35 | Three float TTL coefficients and float max_transition_gap in seconds; separate gc_interval_seconds. Base/decay float, depth int. All four duration settings required, not implicit defaults. | D5: explicit *_ns AgentDuration fields, unchanged dimensionless settings and GC wall seconds. Explicit configuration migration. |
| storage.py:22–43 | Record.new(now: float) creates metadata. | now becomes AgentTimestamp; preserve authoritative graph metadata/content separation. |
| storage.py:59–104 | GraphReader.temporal_candidates(start/end/gap: float), GraphRepository, PayloadRepository, ReadView, Transaction, UnitOfWork. Optional guard_publication context held across publication. | Timestamp/timestamp/duration types. Preserve structural ports, atomic graph+payload publication, pinned generations and optional guard capability. No mandatory reference backend. |
| in_memory.py:15–35 | Conservative temporal candidate scan compares experience starts/ends/gap. | Pure integer comparisons and subtraction, same superset/eligibility behavior. No new temporal index algorithm. |
| topology.py:8–39 | Half-open/point overlap; inclusive predecessor gap; latest float -infinity sentinel; all tied latest ends; no old-to-old rewiring. | Integer predicates and latest timestamp tracking (e.g. optional timestamp rather than a float sentinel), preserving every boundary and batch rule. |
| weight.py:12–44 | BFS shortest paths, unique affects, float fsum, decay**hops. No timestamp arithmetic. | Preserve weight algorithm, float results, direction-insensitive traversal and recalculation. TTL evaluation must not change returned Memory Weight. |
| retention.py:13–56 | Float initial deadline now+k*w; fsum of previous deadline plus propagation/retrieval credits. Rejects overflow or a positive credit lost below deadline precision. | Integer deadlines + D1 deterministic duration quantization. No float conversion of absolute timestamps. Keep additive semantics, no revocation and no zero-credit heap work. |
| expiration.py:11–32 | Heap of (float deadline, UUID), stale entry checked against authoritative deadline; due when deadline <= now. | Heap keys/current time become AgentTimestamp. Keep exact-deadline forgetting, stale-entry safety, rollback rebuild and fragmentation. |
| expiration.py:35–68 | Wall-time Event.wait cadence, min(cadence,TIMEOUT_MAX), GC invokes Memory. | Keep operational seconds and worker lifecycle. Wall cadence never defines logical age. |
| memory.py:80–94,121–174 | Start rebuilds queue/recalculates; every logical operation captures Clock time and expiration validates it before consuming heap. | Validate integer time before mutation, preserve transactional expiration/cleanup and one transaction time. |
| memory.py:270–346 | Atomic single/batch write, new graph weights/TTL, retrieve live then reinforce. | Integer time and approved D1 only. Preserve single-writer synchronization, rollback, batch order independence and no resurrection. |
| memory.py:292–329; indexing.py:15–90 | Pinned reads, liveness rechecks after scoring, maintenance capture uses the same logical clock, readiness/retry/worker fences. | Type changes propagate through capture; preserve all generation, retry and stop/join guarantees. No new indexing stage. |
| search.py:11–33,35–63 | TimeFilter and time_from/time_to float bounds; optional started_in_window uses [lower,upper). Similarity float. | AgentTimestamp bounds/filter contract. Preserve injected boundary policy and metadata/indexed query semantics; do not make optional time_filter mandatory. |
| snapshot.py:26–63,90–139 | JSON v1, scalar clock seconds, config and node timestamps/deadlines, no timeline_id. Some numeric tokens may be integers but still mean seconds. | D2/D4: explicit new version/units and timeline, exact integer temporal fields; never infer units from JSON numeric type. |
| snapshot.py:140–211 | Checks live nodes, identities, overlap, historical Transition eligibility/ties/provable zero-gap omissions. Does not rebuild historical links. | Preserve graph/history checks with integer arithmetic; rebuild only weights/queue/index. No initial, retrieval or propagation credit at restore. |
| memory.py:210–259 | Export captures time/config/pinned state; restore stages replacement and uses Clock.restoring through store publication guard, or offline compensation for legacy two-field adapters. | D3: Memory-only atomic restore plus explicit host orchestration. Do not retain hidden controller access or pass a mutating clock context through a storage hook. |
| tests/conftest.py; tests/test_*.py; tests/backend_contract.py | Seconds Tick and local AgentClock, temporal/TTL literals, nextafter precision tests, historical independent models and failure schedules. | Actual FAR.clock owner + ManualTimeSource in integration tests, injecting only owner.view. Convert units with documented reasons, preserve historical assertions and independent oracles. |
| examples/custom_storage.py:32–52,90–127 | Independent all-candidate graph adapter and guarded atomic publication; example owns old clock lifecycle. | Migrate temporal port signatures and example host orchestration; preserve independent implementation and shared conformance tests. |
| examples/smoke.py, benchmark.py, *.toml | Host imports old Memory AgentClock. Benchmark uses seconds points/coefficients, controlled float source, four readers, export/restore/expiry. | External real clock/manual source; equivalent ns histories/configuration and D3 host-owned restore. Wall benchmark timings remain ms. |
| README.md; docs/implementation.md, storage-adapters.md, validation.md, benchmarks.md | Seconds-based API, local clock exports and joint restoration instructions. | Document every public break and approved policy. Retain historical reports as historical evidence and distinguish new validation. |
| pyproject.toml; .github/workflows/ci.yml | Zero runtime deps; Linux Python 3.11/3.14 matrix; wheel smoke uses --no-deps. | Add shared contracts dependency, concrete clock only for test/example tooling. Supply matching private/local artifacts to checks and clean wheel install. Do not rely on Windows default source for Linux/manual test examples. |

No temporal schema or index inside an external persistent backend is assumed. The independent adapter currently returns all temporal candidates; the reference backend scans rows. Both must still pass their public conformance suite after signature changes.

## Decisions for approval

### D1 — Deterministic TTL quantization

Memory design §§6.1/9.3 specifies formulas but no sub-nanosecond policy. Coefficients have duration units, while weight/intensity/decay remain floating point.

| Candidate | Consequence for positive fractional duration x |
|---|---|
| Floor | Shortens each grant by <1 ns. x<1 becomes zero. For initial TTL this requires rejecting the write or approving a separate minimum rule; it cannot silently preserve a strictly positive initial duration. Small retrieval/propagation can disappear. |
| Ceiling | Extends each grant by <1 ns. Every strictly positive result grants at least 1 ns. Zero stays zero. Repeated operations have an upward bias bounded by their number of quantized grants in ns. |
| Nearest integer | Error magnitude <=0.5 ns, but x<0.5 becomes zero. Tie behavior must be specified. Nearest-even maps 0.5 to 0 and 1.5 to 2, creating the same initial-positive-duration issue. |
| Explicit deterministic quantization | Must specify quantum, arithmetic, tie/rounding rule and aggregation boundary. A coarse quantum increases error. Fractional carry would add persistent state and snapshot/storage requirements. No carry/coarse quantum is recommended for this migration. |

Exact illustrative durations in ns (binary-exact examples except the explicitly rational extreme):

| Formula/event | Unquantized duration | Floor | Ceiling | Nearest-even |
|---|---:|---:|---:|---:|
| Initial: k=1 ns, w=1.5 | 1.5 | 1 | 2 | 2 |
| Initial: k=1 ns, w=0.25 | 0.25 | 0 | 1 | 0 |
| Retrieval: k=1 ns, w=1.25 | 1.25 | 1 | 2 | 1 |
| Propagation: k=1 ns, I=1, lambda=0.5, d=1 | 0.5 | 0 | 1 | 0 |
| Two affective credits of 0.5 ns, summed first | 1 | 1 | 1 | 1 |
| Same two credits rounded separately then added | 0.5 + 0.5 | 0 | 2 | 0 |
| Very small positive result, 1/(2**1074) ns | >0, <0.5 | 0 | 1 | 0 |
| k=10**400 ns, w=1.5 | 15*10**399 | Exact integer | Exact integer | Exact integer |

Recommendation:

- Quantum = 1 ns, **ceiling once per recipient per operation**, not per affective contributor.
- Each new node gets Q(k_init*w) from its final-batch float weight.
- One retrieval gets Q(k_ret*w).
- For each pre-existing target in a write_batch, sum the exact individual new-affect propagation terms, then apply Q once to that sum. A single write is a one-element batch. Do not combine initial and propagation grants for new nodes.
- Define Q(p/q)=(p+q−1)//q for nonnegative rational p/q; Q(0)=0. No residual fractional state, epsilon, TTL cap or implicit minimum correction.
- Evaluate TTL products using exact integer/rational arithmetic over the **actual finite float inputs' binary values** (as_integer_ratio), integer coefficients and integer hop exponents. For initial/retrieval use the existing computed float weight; do not replace the weight calculation. For propagation use the input intensity/decay ratios, avoiding intermediate float overflow/underflow before the approved quantization.
- This explicitly changes TTL arithmetic at sub-ns boundaries, including cases previously lost to float underflow. It does not redefine the returned weight. Large coefficient × finite weight must not overflow merely due to float conversion.
- Quantization is independent of contributor iteration order. Grouping across separate API calls can differ: four 0.25 ns retrieval grants produce 4 ns with per-operation ceiling, whereas one aggregated 1 ns grant produces 1 ns. That bias is part of the approval request, not hidden.
- Keep existing weight/similarity/intensity float validation and failure rollback. Exact TTL arithmetic does not authorize nonfinite weights.

The exploratory dist/clock-migration-baseline/quantization_probe.py used Fraction to verify floor/ceil/nearest-even results, including the extreme positive and 10**400 cases. This is analysis, not a production quantizer implementation.

### D2 — Legacy snapshot compatibility

| Option | Preservation and risks |
|---|---|
| Reject v1 explicitly | Minimal unambiguous contract. Existing bytes remain untouched but cannot be restored by migrated Memory. No fabricated timeline or silent unit conversion. |
| Offline migration utility | Can retain UUIDs/topology/config and emit a separate v2 artifact. Needs an explicitly supplied/attested timeline UUID and a separate conversion/rounding policy for timestamps, clock position and deadlines. Adjacent fractional times can collapse/reorder eligibility; independently rounded clock/deadline can alter remaining TTL. Must validate and reject unrepresentable/collapsed histories instead of silently editing edges. |
| Backward-compatible restore | Same conversion/identity decisions plus runtime version branches inside restoration, stronger rollback burden and a risk of accepting ambiguous legacy data. Read-only Clock cannot independently adopt a legacy identity/time. |

Recommendation: **v2 only, explicit rejection of v1 before mutation; no converter in this migration**. Proposed v2 envelope has version=2, time_unit="ns", clock={timeline_id: UUID string, elapsed_ns: integer}, config, nodes and edges. Clock position here is snapshot metadata, not a controller or concrete ClockSnapshot dependency. Temporal node fields and duration configuration use JSON integers parsed without float conversion. Retain strict shape/duplicate-field validation.

For valid v2, preserve node IDs, historical topology, exact timestamps, deadlines and remaining TTL at the matched restoration point. Rebuild derived weight/queue/index only. There is no promised automatic preservation path for v1 if rejection is approved. A future offline converter would require separate explicit approval, particularly for anonymous timeline provenance and temporal-boundary collapse.

Online/offline Memory export remains supported. An online Memory export is one component snapshot at its sampled logical time, not evidence of a complete coordinated agent checkpoint.

### D3 — Read-only Clock and restoration atomicity

Concrete conflict: Memory design §14 and the current binding install clock state during full replacement. memory.py:241–254 uses Clock.restoring, sometimes with a compensating reset. CLK-01/07/15 gives Memory only now() and timeline_id and assigns restoration to Core. An unmodified read-only Clock offers neither lifecycle access nor a cross-resource commit primitive.

Recommendation: preserve **Memory-local all-or-nothing full replacement**, and make **joint Memory+Clock restoration an explicit host-owned offline transaction obligation**:

1. Host fences all participants, stops Memory and fully joins retiring workers, pauses the owner Clock and captures its pre-operation snapshot.
2. Host restores the owner Clock to the checkpoint's timeline/time through its public API. For a fresh agent, restore Clock before constructing/binding Memory.
3. Memory.restore_snapshot(data, config=...) accepts only stopped Memory, valid v2 data and an injected Clock whose UUID and exact elapsed ns already match the snapshot. It validates/stages rows, payloads, graph, weights and queue; publishes atomically through the existing UnitOfWork; installs effective config/derived state only on success. It **never calls Clock control**.
4. If Memory replacement fails, its old graph, payloads, configuration and derived state remain unchanged. The host restores its saved Clock snapshot before releasing the fence. If compensation fails, the host must remain fenced and must not resume the agent.
5. On success the host releases the recovery barrier and starts the coordinated components. No failed/mixed state may become available to participating consumers.

The existing publication-guard storage capability remains public and tested. It may support read-only precondition validation, but must not be used to smuggle a mutating clock context into Memory. Legacy two-field transactions remain supported under the host's quiescent contract; no new mandatory backend is introduced.

Memory cannot verify PAUSED state from the supplied Clock protocol. Equal UUID/time readings are not proof of quiescence. It must document the host precondition and validate the observable UUID/time match; it must not introspect state/private owner, repeatedly read to infer pause, or temporarily restore its own clock.

This transfers coordination responsibility explicitly; it is **not** a claim that Memory alone retains its old lock-coupled Clock/store publication. All-or-nothing host-visible recovery requires the fence to cover every relevant observer, including direct Clock/store users. Without a cooperating host, unchanged read-only contracts cannot guarantee joint restoration. If the requirement is atomicity for unfenced independent observers, this proposal is insufficient and an additional architecture decision is required. No such decision or Core implementation is made here.

After approval, a test-only host coordinator using the actual Clock owner will verify rollback and fencing. Production FAR.core coordination remains outside scope and must not be reported as implemented.

### D4 — Timeline identity and store provenance

Recommendation:

- Bind Memory to the injected Clock's UUID at construction and expose a read-only Memory timeline_id for host bookkeeping. Validate it before operations that can expire, publish, export or restore state. Never silently rebind an empty or restored Memory.
- For a newly empty store, bind to the current UUID. Host must restore a fresh AgentClock before constructing Memory if it is recovering another timeline; the fresh Clock's initially generated UUID is otherwise only its new timeline.
- Store timeline identity once in the Memory snapshot envelope, not in every node or as a new node type.
- Reject snapshot/Clock/Memory UUID mismatch and a restoration elapsed-time mismatch before publication. No cloning, cross-timeline import, time shifting or ID regeneration.
- An existing nonempty UnitOfWork has no timeline metadata port today. UUID provenance cannot be inferred from node IDs/timestamps. To preserve storage abstractions, propose an explicit optional constructor keyword `store_timeline_id: UUID | None`: **required when attaching nonempty authoritative graph state**, compared with the Clock UUID. For an empty store it may be omitted. This is a host provenance declaration, not a new repository method or persistent metadata mechanism. Wrong/missing declaration must fail before expiration. The host must retain the association when reusing a store between Memory instances.
- This new attachment precondition and Memory timeline_id property require approval. Alternative: extend transactional storage with timeline metadata, which is a larger port/adapter change and is not recommended here.
- Legacy snapshots without identity follow D2, with no guessed or generated replacement identity.
- Use current Memory error families: invalid binding/restore arguments can raise ValueError/InvalidSnapshot; observable identity drift during operation is lifecycle misuse and should fail before mutation. No automatic repair.

The store declaration is necessarily trusted like adapter-provided node metadata. It cannot verify an arbitrary backend's truthful provenance. Adding persistent backends, durable timeline metadata or a cross-agent adoption policy is outside this task.

### D5 — Configuration, numeric validation and public API migration

Proposed explicit behavior changes:

| Old field | New field/type | Conversion of bundled experimental value |
|---|---|---|
| initial_ttl_coefficient | initial_ttl_coefficient_ns: AgentDuration | 3600 s → 3,600,000,000,000 ns |
| retrieval_ttl_coefficient | retrieval_ttl_coefficient_ns: AgentDuration | 600 s → 600,000,000,000 ns |
| propagation_ttl_coefficient | propagation_ttl_coefficient_ns: AgentDuration | 3600 s → 3,600,000,000,000 ns |
| max_transition_gap | max_transition_gap_ns: AgentDuration | 5 s → 5,000,000,000 ns |
| gc_interval_seconds | Unchanged finite positive seconds | 1.0 remains 1.0 |

Benchmark-specific coefficients are converted from their own file, not replaced with the experimental values above. These values remain explicit experimental configuration, not newly approved defaults.

- All logical timestamps/durations must be built-in int values, excluding bool, float, integer subclasses, strings and null. NewType values are ordinary ints at runtime and pass this test.
- Recommend nonnegative timestamps, search bounds, durations and clock readings. This explicitly rejects formerly accepted negative experience times/search bounds and requires approval. Zero-duration experience intervals remain valid points. Do not add a rule rejecting future experience times, which existing histories/benchmarks use.
- Initial coefficient >=1 ns; base weight remains finite >0; retrieval/propagation coefficients and max gap >=0; decay remains finite in (0,1); depth remains integer >=0; GC cadence remains finite >0 seconds.
- No imposed upper bound on integer logical timestamps, durations or deadlines and no float overflow limit on TTL arithmetic. Invalid/nonfinite dimensionless quantities retain existing rejection. Resource exhaustion is not solved with a new arbitrary cap.
- Use the existing Memory ValueError family for invalid direct temporal values, InvalidSnapshot for serialized validation and RuntimeError for lifecycle misuse. This avoids an unrelated general error-model redesign.
- Reject old config keys and float-valued duration inputs. Do not silently multiply runtime values by 10**9, truncate, ceil configuration coefficients or infer units from magnitude.
- For existing human-authored seconds configuration, explicitly rewrite keys and compute decimal seconds ×10**9. A nonintegral result cannot be represented as the proposed integer coefficient and must be rejected for user revision; it is not automatically quantized under D1. For example 1.25 s maps exactly, while 0.25 ns has no integer-coefficient representation. A runtime compatibility converter is not proposed.
- Keep experience/metadata/search field names, replacing their annotations/validation with the actual shared types and documenting ns. Preserve all six Memory operations, storage ports, index/maintenance capabilities, full snapshot replacement and between-run configuration override.
- Re-export the actual shared Clock/time types where useful for the existing public namespace. **Explicitly remove the local Memory AgentClock implementation/export**. Host examples/tests import far_clock.AgentClock and use start(), not resume(). No deprecated concrete-clock wrapper/alias or independent fallback timeline is recommended.
- Runtime dependency is FAR.contracts with the actual clock exports. FAR.clock is test/example infrastructure, not a production dependency forced by the read-only protocol. Keep the current dev version unless a release policy is separately approved; use matching audited local/private artifacts and record identities.
- Update Memory CI/wheel checks for the new dependency. Current --no-deps smoke installation alone will be insufficient. The needed additive contracts source is still uncommitted in its read-only repo; a same-version older artifact lacks the API. Local matching wheels/source are available, but a private dependency publication/CI acquisition mechanism must be explicit before hosted validation.

Removing the exported local AgentClock, changing duration keys, rejecting negative/noninteger temporal inputs, requiring store provenance on nonempty attachment, snapshot v2 and host-owned restoration are the related public breaks submitted for approval. They must be listed in the final migration document rather than hidden as internal refactoring.

## Approval register

| Decision | Recommended resolution | Status |
|---|---|---|
| D1 | Exact-input rational TTL arithmetic, 1 ns ceiling after per-recipient/per-operation aggregation, no carry state | APPROVED (2026-12-03) |
| D2 | Explicit v2 ns+UUID snapshots; reject v1; no offline converter now | APPROVED (2026-12-03) |
| D3 | Atomic Memory-only replacement with exact readonly Clock precondition; external fenced host coordinates/compensates Clock | APPROVED (2026-12-03) |
| D4 | Fixed Memory UUID, mismatch rejection, restore Clock before fresh Memory construction; explicit nonempty-store provenance argument | APPROVED (2026-12-03) |
| D5 | *_ns integer configuration/validation and documented public breaks, including local AgentClock removal; wall GC seconds unchanged | APPROVED (2026-12-03) |

Already approved elsewhere: FAR.clock's fresh-identity adoption/fixed-after-first-success policy. That approval does not approve any new Memory policy above. All five resolutions were approved. D1 requires per-node/per-operation aggregation, exact zero preservation, ceiling and unchanged formulas. D3 assigns Memory-local atomicity to Memory and future coordinated Clock rollback/barriers to Core; full-agent atomicity is not claimed. D4 requires validated explicit provenance for nonempty stores. D5 preserves physical configuration durations and operational wall-time separation.

## Preservation and verification plan after approval

1. Retain the baseline revision as an independent seconds oracle. Run equivalent histories with exactly representable durations scaled by 10**9, normalize UUIDs through recorded input/returned-ID correspondence, and compare membership, complete edge sets, weights, searches, expiration/retrieval behavior and snapshot contents. Use explicit expected arithmetic for quantization/precision differences. Do not use migrated Memory as its own oracle.
2. Migrate domain/storage/search/heap temporal types without changing node types, graph direction/ties, late-arrival or batch semantics. Keep weight computation unchanged. Implement only the approved TTL/configuration policy.
3. Integrate actual far_contracts types. Use real AgentClock+ManualTimeSource in deterministic integration tests, injecting only owner.view. Test freeze/resume, authoritative expiration/reinforcement, exact matched checkpoint restoration and no lifecycle mutation from Memory.
4. Introduce the approved snapshot version/timeline contract and local replacement behavior. Preserve all historical F1–F8 failure guarantees: heap rollback, failed publication, retryable cleanup/index submission, interrupted worker stop, bad Clock samples, zero-credit no-op queue and impossible-history rejection.
5. The old clock-exit regression must become an explicit host-coordinated failure/rollback test plus a Memory-only publication rollback test. Float “unrepresentable positive extension” cases become integer precision-success tests and retained transactional-failure assertions. These changes must be explained by approved public/numeric contracts, not deleted or weakened to pass.
6. Add 1 ns intervals, adjacency, overlap, points/ties, exact/outside gap, expiration at deadline and one ns before, huge absolute timestamps separated by 1 ns, late arrivals and batch permutations. Quantization cases cover positive sub-ns, exact/zero values, multiple credits in different orders, repeated retrieval, huge coefficients/weights and batches.
7. Run both storage adapters' conformance suite and historical concurrency/failure schedules repeatedly. Verify no partial graph/queue/config publication, stale worker writes, lost maintenance or unauthorized Clock control.
8. Build Memory sdist/wheel and install matching dependency wheels into a clean environment. Verify actual import roots with -I and pip check. Do not build/edit dependency repositories. Reuse/copy validated read-only artifacts or build dependency source copies inside Memory-local ignored staging if needed.
9. Update examples/adapter docs/public API migration guide and CI dependency composition. Use ManualTimeSource for platform-independent smoke tests. Complete docs/clock-migration.md and docs/clock-migration-validation.md only when their claimed final design/results actually exist.
10. Inspect FAR.core requirements without edits: establish one Clock owner, inject only views, migrate consumer units, coordinate recovery/checkpoints and preserve true capture-time mapping. Current sensory.py:7–19 has no Clock composition, and core/hearing.py:208–210 supplies ADC/host receipt timing without agent mapping. None of that integration is implemented here.

### Performance baseline for later comparison

Executed nine fresh-process runs of the unchanged examples/benchmark.py: three each at 96, 384 and 1,536 nodes with examples/benchmark.toml. Workload is the existing sensory/mixed/batch chain, 128-byte payloads, four retrieval callers, index outage/retry, online export, offline restore and full logical expiration. Raw JSON is under ignored dist/clock-migration-baseline/benchmark-*.json. Initial trial uses benchmark-SIZE.json; subsequent trials use benchmark-SIZE-trial-2/3.json.

Commands used `$env:PYTHONPATH=(Resolve-Path src).Path` and:

```powershell
../FAR.contracts/.venv/Scripts/python -B examples/benchmark.py --size 96 --config examples/benchmark.toml
../FAR.contracts/.venv/Scripts/python -B examples/benchmark.py --size 384 --config examples/benchmark.toml
../FAR.contracts/.venv/Scripts/python -B examples/benchmark.py --size 1536 --config examples/benchmark.toml
```

Each was repeated in a fresh process for three trials; each exited 0. Medians of the per-process statistics:

| Nodes | Sensory nodes/s | Mixed nodes/s | Batch nodes/s | Retrieve p50/p95/p99 ms | Expire ms | Export ms | Restore ms |
|---|---:|---:|---:|---|---:|---:|---:|
| 96 | 3995.3 | 2413.7 | 9945.9 | 0.0199 / 0.0580 / 0.1726 | 0.3950 | 1.8233 | 11.4032 |
| 384 | 3166.8 | 2686.6 | 7295.7 | 0.0281 / 0.0568 / 0.0943 | 1.8391 | 5.9570 | 73.5316 |
| 1536 | 2865.5 | 2171.0 | 3410.4 | 0.1663 / 0.4939 / 0.6201 | 7.9002 | 28.5674 | 984.9227 |

These are synthetic local baselines, not performance budgets. The harness covers temporal candidate selection within writes, not an isolated temporal-index microbenchmark. Quantile/UUID/scheduling variation and rational TTL arithmetic cost must be reported honestly after migration. No optimization is proposed now.

## Historical pre-approval gate and limits

| Area | Current status |
|---|---|
| Existing Memory baseline behavior and both adapters | PASS in executed tests |
| Migration inventory and decision proposals | Complete for review |
| Integer migration and new Clock ownership/restore policies | Was BLOCKED; subsequently APPROVED |
| New-contract behavioral equivalence, final packaging/performance | NOT ASSESSED until implementation |
| FAR.core/full-agent coordinated restoration | DEFERRED, outside modification scope |
| Physical Windows sleep/hibernation | UNVERIFIED; no disruptive operation performed |
| Production readiness | NOT ASSESSED |

At Phase 1–2, changes were restricted to this assessment and ignored baseline artifacts. The owner then explicitly approved D1–D5 and authorized implementation. See [final migration design](clock-migration.md) and [validation](clock-migration-validation.md) for completed work, exact evidence, current limits and repository status. No authoritative specification was edited.
