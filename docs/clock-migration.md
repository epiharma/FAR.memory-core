# Integer nanoseconds and shared Clock integration

D1–D5 were explicitly approved on 2026-12-03, including the owner's clarifications. Authority remains Memory Revision 3 plus Clock Revision 1 (CLK-01–15). This is a compatibility migration, with public breaks listed below. No authoritative specification or dependency repository was changed.

## Ownership and dependency direction

Production Memory imports AgentTimestamp, AgentDuration and Clock from FAR.contracts. It does not import FAR.clock, own a physical source, create an authoritative clock or start/pause/restore one. The local Memory AgentClock implementation is removed. The host injects a separate read-only consumer view.

```mermaid
flowchart LR
    Host -->|lifecycle and restore| Owner[FAR.clock owner]
    Owner --> View[Read-only Clock view]
    Host -->|store and configuration| Memory
    View --> Memory
    Memory --> U[UnitOfWork]
    U --> GraphRepository
    U --> PayloadRepository
    Memory --> SearchIndex
```

FAR.contracts is the sole runtime dependency. FAR.clock is a development/test/example dependency. Both are currently 0.1.0.dev0 and matching private/local artifacts are required. The version alone cannot distinguish the additive clock contracts from an older same-version build. Validation checks actual wheel contents/import origins. Hosted CI requires the matching packages through the configured FAR_PYTHON_INDEX_URL secret; no hosted run or package publication is claimed.

Memory.start/stop still manage Memory's original GC/index/cleanup workers. Their lifecycle does not control Clock. Actual AgentClock + ManualTimeSource tests and examples work without Windows native source construction. Native system sleep compliance is not inferred from them.

## Representation and validation

All experience intervals, NodeMetadata temporal fields, creation times, deadlines, clock readings, temporal candidate arguments, search bounds, heap keys and snapshot temporal fields use integer ns. AgentTimestamp and AgentDuration are the actual distinct shared NewType aliases. They remain ordinary ints at runtime.

Built-in nonnegative ints are required; bool, float, integer subclasses, strings and null are rejected at temporal input boundaries. Optional search bounds retain None as absence. NodeMetadata validates all four time fields. Experience start <= end is preserved, with start == end representing a point. Future experience timestamps remain permitted; no end<=now requirement was introduced. There is no package-imposed integer magnitude cap or float conversion for absolute time.

Type annotations distinguish timestamps from durations across ports. Direct Memory validation retains ValueError; malformed snapshots use InvalidSnapshot; lifecycle errors use RuntimeError. Errors from the real Clock/source and storage adapters propagate. Source/clock values are validated before expiration consumes the heap. Memory binds to a UUID and rejects observed Clock identity drift before stored-state mutation.

Weight, affective intensity, decay and similarity stay finite floating-point quantities under their existing rules. The weight implementation is unchanged: shortest paths, unique affects, both stored edge directions for traversal, same decay/depth and fsum. No age decay, weight cap or cognitive interpretation was added.

## D1: duration arithmetic and aggregation

The formulas remain:

```text
initial_TTL(v) = k_init * w(v)
retrieval_delta(v) = k_ret * w(v)
propagation_delta(v,u) = k_prop * I(u) * lambda^d(v,u)
```

For TTL only, finite numeric inputs are represented exactly as rational values of their actual binary floats; coefficients are integer ns. Initial/retrieval use the existing computed float weight. Propagation evaluates the individual intensity/decay/hop formula without intermediate floating overflow/underflow. This arithmetic does not change the returned weight.

Q(p/q) = ceiling(p/q) = -((-p)//q), with Q(0)=0. Apply Q once per recipient per operation:

- Initialize each new node from its final-batch weight.
- Aggregate all new affective contributions to each pre-existing target within a write/batch, then quantize their sum once.
- Quantize the single retrieval grant once and add it to the existing integer deadline.

No new node receives propagation credit in addition to its initial TTL. Contributor iteration order cannot affect rational aggregation. Zero credit changes neither a deadline nor its heap entry. No residual fractional carry, epsilon, age term, cap or new processing stage was added.

A positive grant below 1 ns becomes 1 ns, including a positive term that ordinary floating multiplication would underflow. Two 0.5 ns contributions in one batch grant 1 ns, not 2. Separate operations quantize separately, so repeated positive sub-ns grants have an upward bias of less than 1 ns per quantization. Initial positive TTL remains positive. Extremely large integer coefficients remain exact; absolute deadlines are never passed to float, fsum or isfinite.

## D5: configuration and public changes

| Previous seconds key | Required integer ns key | Bundled experimental value |
|---|---|---:|
| initial_ttl_coefficient | initial_ttl_coefficient_ns | 3,600,000,000,000 |
| retrieval_ttl_coefficient | retrieval_ttl_coefficient_ns | 600,000,000,000 |
| propagation_ttl_coefficient | propagation_ttl_coefficient_ns | 3,600,000,000,000 |
| max_transition_gap | max_transition_gap_ns | 5,000,000,000 |

The benchmark file retains its own physical settings: 3600, 2, 4 and 1 seconds become 3,600,000,000,000; 2,000,000,000; 4,000,000,000; and 1,000,000,000 ns. gc_interval_seconds remains operational wall seconds, including its previous positive finite validation and wait behavior. It never determines logical visibility. Approved weight defaults are unchanged. Duration coefficients and gap still have no newly introduced behavioral defaults.

Initial coefficient must be >=1 ns; retrieval/propagation/gap may be zero. Existing positive base weight, finite normalized intensity, strict (0,1) decay and integer nonnegative depth rules remain. Old keys and fractional duration values fail explicitly. Human-authored seconds configuration must be rewritten to explicit ns; nonintegral ns coefficient conversion requires user revision rather than silent quantization. D1 applies to calculated TTL grants.

Public changes:

- Experience/metadata field names stay unchanged; their temporal types/units become AgentTimestamp/ns.
- SearchQuery and TimeFilter time bounds become AgentTimestamp. GraphReader temporal_candidates uses timestamp/timestamp/AgentDuration.
- MemoryConfig adopts the four *_ns keys. TOML and snapshot configuration use those keys.
- Memory exports the actual AgentTimestamp, AgentDuration and Clock. The former Memory AgentClock export/implementation is removed; hosts import FAR.clock and call start(), not the old resume().
- Memory.timeline_id reports its fixed binding. Nonempty store attachment requires the new store_timeline_id UUID keyword, matching the supplied Clock.
- Snapshot v2 replaces v1; Memory restore requires an already-restored matching Clock and performs no Clock control.

All six consumer operations and storage/search/maintenance extension capabilities remain. Transaction.guard_publication remains an optional adapter capability with unchanged rollback semantics. No mandatory new backend or timeline metadata storage port was introduced.

## D2/D4: snapshots and timeline association

The UTF-8 JSON v2 envelope contains exactly version=2, time_unit="ns", clock={timeline_id,elapsed_ns}, config, nodes and edges. UUIDs remain strings, payloads remain base64 and temporal numeric fields are JSON integers. v1 is explicitly rejected as unsupported before replacement, including v1 documents whose numeric values happen to be integer tokens. There is no legacy converter or backward-compatible restore branch.

The schema keeps original IDs, payloads/intensities, device/schema identities, historical edges, experience/creation times, expiration deadlines and effective configuration. Weight, heap and index remain derived. Snapshot decode retains duplicate/shape/type/liveness checks and historical graph validation, including the provable zero-gap predecessor check. Restore never creates new historical edges, initializes TTL again, propagates affect again or reinforces retrieval.

Logical time starts at zero and the injected UUID is authoritative. Memory binds at construction. An empty store may bind to that UUID directly. A nonempty store has no existing timeline metadata port, so the host must explicitly declare store_timeline_id; missing/wrong association is rejected without expiration or stored-state mutation. The host retains this provenance when reusing a store. The declaration is trusted adapter/host metadata, not proof inferred from node identities.

For fresh-agent recovery, restore the owner Clock before constructing Memory. Its initially generated UUID can otherwise be replaced by the first valid Clock restore under FAR.clock's already-approved identity policy. Memory never silently rebinds. Snapshot/Memory/Clock identity mismatch is rejected. Cross-timeline import, cloning and timestamp shifting remain outside scope.

Python's runtime JSON integer/string resource guards can still reject exceptionally large serialized values, and finite dimensionless inputs remain required. No global interpreter digit-limit setting is changed. Arithmetic/temporal validation does not introduce a numeric upper bound. Validation includes timestamps of 10**1000 ns with 1 ns differences and coefficients of 10**400 ns.

## D3: exact local restoration and future host coordination

Memory's full replacement remains offline only. stop() must finish joining retiring workers before restoration can enter; an interrupted shutdown retains its worker handle and rejects restart/restore until stop succeeds. This preserves stale-worker/UUID-reuse fencing.

The host establishes a quiescent barrier covering all relevant consumers, stops Memory, pauses/restores the authoritative Clock to the checkpoint UUID and elapsed time, and then invokes Memory.restore_snapshot. Memory validates that UUID/time match, stages all authoritative data, recalculates weights, builds the replacement queue and commits through the supplied UnitOfWork. Only after successful store publication are configuration and derived state installed. Any validation/staging/publication failure retains the preceding Memory state. No Clock method is called except now() and reading timeline_id.

Clock's read-only interface cannot expose PAUSED state or prove host quiescence. Observing a matching time is not proof of a barrier. Memory does not infer pause by repeated reads, inspect a private owner or accept a hidden controller/context. Its local publication guarantee assumes the host honors the quiescence contract.

If Memory restoration fails after the host moved Clock, the host must compensate Clock to its previous snapshot before releasing the barrier. If compensation fails, the host must keep the agent quiescent. Core must coordinate the same recovery with every other component and durable checkpoint publication. None of that production Core mechanism is implemented here. tests/host_support.py is test-only orchestration used to verify local failure paths and expected host compensation; it is not full-agent coordination.

The README demonstrates a single-host manual-source checkpoint. Online Memory export still captures a consistent component generation at one sampled logical time without reinforcement. A production multi-component checkpoint needs host coordination, including matching Clock/component snapshots. Successful component export/restore alone establishes no full-agent restoration atomicity.

## Preserved behavior and historical regressions

Four primitive node types, exact half-open/point semantics, all tied nearest predecessors, inclusive gap, late arrival, no historical rewiring, order-independent batches and graph fragmentation are preserved. Weight, initial/additive TTL rules, exact-deadline forgetting, no resurrection/revocation, and nonreinforcing reads/search/index/export are preserved.

Existing 74 tests remain represented. Integer historical vectors now describe small ns test histories, deliberately exercising approved quantization. Fractional deadline expectations use documented ceiling (22.5→23 ns, 16.5→17 ns), not approximate assertions. The old nextafter gap case becomes an exact one-ns-outside case. Historical model deadlines apply the approved rounding; their independent topology/Floyd–Warshall oracles are retained. The independent physical-equivalence scenario separately scales seconds by 10**9 and compares against an archived pre-migration implementation.

Float precision/overflow rejection is no longer an expected failure for integer deadlines: those regressions now assert successful exact huge-time grants, then inject real backend publication faults and retain rollback assertions. The former mutating-clock context-exit test now injects an adapter publication-guard exit failure and verifies unchanged Memory plus explicit test-host Clock compensation. All heap, cleanup retry, index retry, worker-stop, stale-generation and malformed-history guarantees remain exercised.

## Integration handoff

FAR.core remains unchanged. It must own one Clock, distribute separate views, migrate every producer/consumer to ns on that timeline, retain store provenance, and implement coordinated checkpoint/restore barriers and compensation. Existing ADC/host receipt timing still needs approved capture-time mapping; Memory does not substitute arrival time or implement uncertainty semantics.

Storage authors update temporal signatures and exact integer fields, preserve pinned read generations and atomic graph/payload replacement, retain optional guarded publication, and rerun both the reusable conformance suite and backend-specific failures. Persistent storage, distributed clocks, new nodes/edges/similarity/cognitive logic and Pain/Bliss detectors were not added.

See [validation](clock-migration-validation.md) for executed tests, build/install evidence, performance comparisons, fingerprints, limitations and the independent readiness gates.
