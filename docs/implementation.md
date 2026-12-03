> Historical seconds-based implementation record. Current API and migration results are in [clock-migration.md](clock-migration.md) and [clock-migration-validation.md](clock-migration-validation.md).

# Implementation handoff

The implementation follows [FAR Memory design revision 3](../../FAR.intellectual-artifacts/FAR.memory-core/docs/design/FAR-memory-design.md), dated 2026-11-30. Its source file had SHA-256 `8ec0761a47c3dc0f7fb27591ad1ebc1b995c621087568eb7305862f52917499b` during validation.

## Starting point and acceptance gates

The target repository had an unborn `main` branch, no files, no repository instructions, and zero discovered tests. The neighboring audio package established a Python 3.11+, setuptools, pytest, and Ruff convention. The historical `ai-entity` Memory package implements semantic Neo4j/LLM behavior with different storage and graph contracts. This package uses Python's standard library for all runtime facilities.

The following milestones and counts describe the original implementation. The subsequent [independent audit](architecture-audit.md) records the defects found on the committed baseline and the scope of the current integration verdict.

| Gate | Acceptance criterion | Tests passed |
|---|---|---:|
| 1. Inputs, configuration, and clock | Validate all primitives, schemas, coefficients, and agent pause/resume | 3 |
| 2. Storage | Old readers retain a consistent generation and failed transactions publish neither store | 4 |
| 3. Topology | Handle points, half-open intervals, ties, exact gaps, and late arrivals | 6 |
| 4. Weights | Match an independent all-pairs shortest-path reference on generated graphs | 7 |
| 5. Retention | Initialize from final weights and add each eligible affective or retrieval credit | 8 |
| 6. Atomic writes | All 24 permutations of a four-type batch agree and injected commit failures roll back | 10 |
| 7. Reads | Separate content from metadata and report directions relative to the requested node | 11 |
| 8. Forgetting | Reclaim logically at the boundary, recompute survivors, and reclaim physical content asynchronously | 15 |
| 9. Search | Apply filters and threshold, then return the highest normalized similarities up to the query limit | 17 |
| 10. Index maintenance | Failed and delayed indexing preserves graph state and recovers from authoritative content | 19 |
| 11. Snapshots | Round trips preserve authoritative state and failed offline replacement preserves the previous run | 23 |
| 12. Concurrency | Force both retrieval/expiration orders, concurrent readers, simultaneous retrievals, and online export during commit | 28 |

## Requirement traceability

Implementation paths are relative to `src/far_memory_core`. Test modules are under `tests`.

| Approved design sections | Implementation | Validating tests |
|---|---|---|
| 2–3. Four occurrence types, immutable original metadata/content, per-device identity, affect in [0,1] | `domain.py`, `storage.Record`, `Memory.write_batch` | `test_domain.py`, `test_writes.py`, `test_snapshot.py` |
| 4, 9.3. All overlaps, all most recent eligible predecessors, delayed arrivals, final batch topology | `topology.py`, `GraphReader.temporal_candidates` | `test_topology.py`, `test_writes.py`, `test_histories.py` |
| 5. Unique bounded shortest paths including self, both directions, topology-driven weights | `weight.py`, `Memory._expire`, `Memory.write_batch` | `test_weight.py`, `test_expiration.py`, `test_histories.py` |
| 6.1, 9. Weight-driven TTL, additive retrieval, affective-only propagation to pre-batch nodes | `retention.py`, `Memory.retrieve` | `test_retention.py`, `test_reads.py`, `test_writes.py`, `test_failure_recovery.py` |
| 6.2, 13. Exact logical expiry, atomic due batch, fragmentation, heap and physical cleanup | `expiration.py`, `Memory._expire`, `Memory._cleanup` | `test_expiration.py`, `test_concurrency.py`, `test_failure_recovery.py` |
| 7. Shared logical time, shutdown pause and offline restoration | `clock.py`, `Memory.restore_snapshot` | `test_domain.py`, `test_snapshot.py` |
| 8–10. Ownership, atomic single/batch writes, four public read contracts | `memory.py`, `domain.py`, `search.py` | `test_reads.py`, `test_writes.py`, `test_search.py`, `examples/smoke.py` |
| 10.2–11.1. Schema-selected strategies, similarity-only ranking, asynchronous rebuild and retry | `search.py`, `indexing.py`, `Memory.rebuild_index` | `test_search.py`, `test_indexing.py`, `test_failure_recovery.py` |
| 11–12. Replaceable repositories, atomic publication, single writer/multiple readers | `storage.py`, `in_memory.py`, `memory.py` | `test_storage.py`, `test_writes.py`, `test_concurrency.py` |
| 14. Consistent export, offline validated replacement, recreation of derived state | `snapshot.py`, `Memory.export_snapshot`, `Memory.restore_snapshot` | `test_snapshot.py`, `test_concurrency.py`, `test_histories.py` |
| 15. Typed immutable external configuration, future-only TTL/gap changes | `config.py`, `Memory.start`, `Memory.restore_snapshot`, `examples/experimental.toml` | `test_domain.py`, `test_snapshot.py`, `examples/smoke.py` |

## Binding and adapter decisions

These decisions describe the Python implementation. FAR-wide interoperability decisions remain open.

- The caller submits one selected sensory chunk, dispatched primitive command, or affective occurrence per input. The acquisition source determines when to submit it. Logical timestamps use seconds on one monotonic agent timeline. Devices and node identities use UUIDs. Sensor and command payloads use immutable bytes and a schema name with a positive integer version.
- The Python configuration uses a TOML `[memory]` table. Finite positive base weight and initial coefficient give even an isolated ordinary node a positive TTL. The binding requires positive GC cadence, nonnegative reinforcement coefficients and transition gap, integer depth ≥ 0, and 0 < decay < 1. These range choices and file format are local. A deadline outside finite floating-point range fails the transaction.
- One active Memory instance owns each graph/payload unit of work. The in-memory adapter copies maps on writes and shares immutable payload bytes and edge sets across pinned read generations. The writer lock covers graph publication and the derived expiry queue. Independent read operations can process their pinned generations concurrently. The adapter exposes a conservative temporal candidate query and Core applies the approved eligibility and tie rules.
- CoTemporal edges use canonical endpoint ordering internally. Unit-cost breadth-first searches discover affected neighborhoods and compute shortest distances. Affected survivors are recomputed once after batch removal. Retrieval uses the current weight in the same transaction that checks the node and extends its deadline.
- Deadline updates are staged inside the write or retrieval transaction under the writer lock. A failure rebuilds the heap from committed rows. Positive extensions can leave stale entries, which Core checks against the current deadline. Zero-credit retrievals leave the heap unchanged. GC rejects nonfinite logical time before consuming the heap. It polls on a configurable wall-time cadence. Failed physical cleanup or failed submission remains pending for the next collection. Old reader snapshots can retain immutable payload bytes until release.
- One maintenance worker serializes index publication, index rebuild, and physical cleanup. It encodes content outside the writer lock and checks liveness before and after index publication. Similarity searches recheck liveness after scoring and reject a changed run. Metadata reads and exports pin their view at capture. Maintenance reads content through the payload repository. Explicit retry requeues failed IDs, or schedules a full rebuild after reset submission or execution fails. Stop joins the worker before allowing restart or restore. If close raises, another stop finishes that join.
- Search tie order and metadata-only order have no public guarantee. A sample requires a registered strategy for its exact type and schema version. Time-bound interpretation is caller-selectable. The optional start-time policy uses a lower-inclusive, upper-exclusive window. Affective nodes support metadata queries. Affective sample comparison awaits a defined contract.
- Local errors use `KeyError` for missing/forgotten IDs and missing strategies, `ValueError` for invalid input, `RuntimeError` for lifecycle misuse, and `InvalidSnapshot` for malformed serialized state. Backend failures propagate from primary transactions. Index failures are logged and can be retried.
- The portable binding emits UTF-8 JSON version 1 with base64 payloads, UUID strings, logical clock time, effective configuration, nodes, and edges. The host pauses the shared clock for offline restore. Restore checks schema shape, finite values, liveness, UUID uniqueness, edge directions, temporal consistency and required CoTemporal links. An omitted zero-gap predecessor is provable when its creation strictly preceded the successor. Historical gaps and write boundaries can differ from the current configuration. Restore preserves the recorded transitions and rejects impossible history.
- The in-memory transaction can register a clock context through `Transaction.guard_publication`. After staging rows, payloads, weights and the replacement heap, the store holds its publication lock across clock installation and the map swap. Clock exit failure restores the old maps before readers resume. Core installs the effective configuration and queue under its writer lock after success. Legacy two-field transactions remain supported for a quiescent offline host. They install the clock immediately before commit and restore the old time on a failed commit. An external clock must honor its rollback contract. Durable cross-resource crash recovery is open.

## Remaining integration work and limits

The approved in-memory behavior is implemented. Upstream acquisition and downstream cognitive consumers remain separate integration work. The host supplies a shared clock, experimental coefficients, and any domain similarity strategies.

Open FAR decisions include acquisition selection and baseline maturity, Action/result correlation, sensor timestamp conversion, timestamp precision, API errors and idempotency, interoperability of schema versions and payloads, canonical snapshot/clock coordination, search time bounds and ties, affective sample search, and retry policy. Production retention defaults, database adapters, distributed synchronization, crash recovery, and media-specific comparison models require separate decisions.

The reference backend scans temporal candidates and similarity entries in memory, copies maps at transaction boundaries, and visits bounded neighborhoods for each affected weight. Snapshot validation can examine every node pair. Index backlog, stale heap entries and retained payloads can grow under sustained load. The [local benchmarks](benchmarks.md) quantify short synthetic workloads. Production retention, external integrations and cognitive effectiveness remain unmeasured.

## Storage adapter handoff

The constructor already supported substitution. The package now re-exports the reader, transaction, graph value and strategy key types required to implement those ports through one public namespace. An independently implemented process-local store and index exercise the existing Memory code. A second backend passes the same guarded-publication contract tests as the supplied reference backend. The historical architecture audit and measurements describe the reference implementation. [Adapter guide](storage-adapters.md)
