# Connecting a storage adapter

Memory already accepted infrastructure objects before this handoff. Its constructor imports concrete classes to supply defaults. With both dependencies supplied, the six operations, expiration, index maintenance, export and restore use their public ports. The original top-level API omitted the transaction and read-view constructors and record, edge, reader and strategy-key types needed for a complete adapter. These are now public imports from `far_memory_core`. No Memory algorithm or constructor signature changed.

```mermaid
flowchart LR
 Host -->|config and shared Clock| Memory
 Host -->|constructs| U[UnitOfWork]
 Memory -->|read or transaction| U
 U --> GraphRepository
 U --> PayloadRepository
 Memory -->|derived work| SearchIndex
 Memory -->|type and schema| SimilarityStrategy
```

## Composition

Use one active Memory owner per store. The host owns connection pools, paths, credentials and index settings. Construct those resources first, then pass the unit of work, index and strategy mapping to Memory. Keep the eight domain settings in MemoryConfig. Omitting either storage dependency selects its in-memory default. Graph and payload repositories enter through the unit of work because their visibility and rollback must agree.

The following example runs from the project or unpacked sdist. The first import refers to the external example shipped there. All infrastructure ports and domain types are available from the installed wheel.

```python
from examples.custom_storage import ExampleIndex, ExampleStore, Exact
from far_clock import AgentClock, ManualTimeSource
from far_memory_core import Memory, MemoryConfig, NodeType, PayloadSchema

clock = AgentClock(ManualTimeSource())
config = MemoryConfig.from_toml("examples/experimental.toml")
schema = PayloadSchema("command", 1)
clock.start()
with Memory(
    config,
    clock.view,
    unit_of_work=ExampleStore(),
    search_index=ExampleIndex(),
    strategies={(NodeType.ACTION, schema): Exact()},
) as memory:
    assert memory.config == config
clock.pause()
```

The [README](../README.md) shows explicit reference adapters. The [external example](../examples/custom_storage.py) implements a global edge set, record map, immutable experience values and a separate exact-match index. It constructs detached read copies and swaps both authoritative stores together. The example favors inspection over efficiency.

## Public contracts

All types below except standard-library types import from `far_memory_core`. Protocols are structural. `NodeId` is UUID. `Experience` is the union of the four immutable input types. Core validates inputs and owns temporal eligibility, edge direction, weights, deadlines and logical expiration. Storage receives the resulting operations. Propagate backend errors to the caller of the port. Authoritative transaction failure must leave the preceding committed generation intact.

| Port and signature | Semantics and failure behavior |
|---|---|
| GraphReader.get(node: UUID) → Record | Fetch by identity or raise KeyError. Record(metadata: NodeMetadata, schema: PayloadSchema or None, intensity: float or None) contains enough information for traversal without loading fragment bytes. |
| GraphReader.nodes() → Collection[UUID] | Enumerate every row in the selected generation, including staged rows inside a transaction. Membership provides existence checks. Core sweeps due rows using the logical clock. |
| GraphReader.temporal_candidates(start: AgentTimestamp, end: AgentTimestamp, gap: AgentDuration) → Collection[UUID] | Include every overlapping interval or point and every possible predecessor within the inclusive gap. Returning all IDs is valid. Core applies exact boundaries and ties. |
| GraphReader.adjacent(node: UUID) → Collection[Edge] | Return each incident edge once at either endpoint, or raise KeyError for a missing node. Edge(source: UUID, target: UUID, type: EdgeType) retains stored orientation. Core supplies ordered CoTemporal endpoints. |
| GraphRepository.put(row: Record) → None | Insert or replace by metadata.id, including Core's weight/deadline updates. Preserve existing incident edges on update. GraphRepository extends GraphReader. |
| GraphRepository.link(edge: Edge) → None | Both endpoints already exist in the transaction. Repeating the same edge is idempotent. Reject invalid endpoints or self-links. Roll back the transaction on error. |
| GraphRepository.remove(node: UUID) → None | Remove the row and its incident edges atomically. Preserve surviving rows and edges. Core calculates survivor weights. |
| PayloadReader.get(node: UUID) → Experience | Return original typed immutable experience or raise KeyError. This read has no retention effect. |
| PayloadRepository.put(node: UUID, item: Experience) → None | Insert original content under a fresh UUID. Duplicate insertion raises ValueError. PayloadRepository extends PayloadReader. |
| PayloadRepository.discard(node: UUID) → None | Physical, idempotent deletion. Logical node removal can precede physical cleanup. An old read view must retain its original content. |
| UnitOfWork.read() → ReadView | Pin one committed graph and payload generation together. ReadView(graph: GraphReader, payloads: PayloadReader) must remain usable after the writer commits, including replacement. Its lifetime ends when callers release it. |
| UnitOfWork.transaction(*, replace: bool = False) → AbstractContextManager[Transaction] | Yield transaction-scoped writable graph and payload repositories. Normal exit commits both together. Exceptional exit discards staged updates. Replacement starts with both stores empty and leaves old views usable. |
| Transaction(graph, payloads, guard_publication=None) | Core may call the optional registration function with one AbstractContextManager[None]. Enter that context across publication. If entering, publishing or exiting fails, restore the previous generation before unlocking readers. |
| Clock.now() → AgentTimestamp; Clock.timeline_id → UUID | Actual far_contracts read-only protocol: integer nonnegative ns on one authoritative timeline, supplied through a separate consumer view. |
| SearchIndex.put(key: StrategyKey, node: UUID, encoded: bytes) → None | Insert/update the encoded entry for that identity and key. StrategyKey is tuple[NodeType, PayloadSchema]. |
| SearchIndex.discard(node: UUID) → None; clear() → None | Remove an ID idempotently or clear all entries. Core can rebuild the entire index from authoritative live content. |
| SearchIndex.search(key, sample: bytes, strategy: SimilarityStrategy) → Iterable[tuple[UUID, float]] | Score candidates for the requested key against the encoded sample. Return normalized scores. Core filters stale IDs against a pinned live graph and ranks/limits matches. |
| SimilarityStrategy.encode(payload: bytes) → bytes; similarity(sample: bytes, candidate: bytes) → float | Encode original bytes and compare encoded values in [0,1]. Strategies and index must support concurrent queries and maintenance. |

## Publication, failures and lifecycle

A writer sees its own staged changes. Other readers see the entire previous generation until successful publication. Serialize concurrent mutations and detach committed maps from any retained writable handles. Graph and payload writes, metadata updates, incident-edge removal and the final replacement must commit under the same authoritative boundary. For example, a single transactional engine with graph and payload tables can meet the contract. A database graph with independently overwritten files or objects is unsupported unless an adapter supplies an equivalent atomic version-publication protocol, rollback and old-reader lifetime management.

The host starts/stops Memory workers independently of Clock lifecycle. Memory receives only the read-only Clock. Before restoration, establish a host-wide quiescent barrier, stop/join Memory, pause and restore the authoritative Clock to the v2 snapshot UUID/time, then invoke Memory.restore_snapshot. Memory validates that exact match and atomically replaces its own state. On failure it preserves its preceding graph, payloads, configuration and derived state without changing Clock. Host-level Clock compensation and full-agent coordination remain future FAR.core work.

The optional publication guard remains an adapter capability with unchanged enter/exit rollback semantics. Memory no longer passes a mutating Clock context into it. Legacy two-field transactions remain usable under the same quiescent host precondition. Durable crash recovery remains open.

A nonempty UnitOfWork attachment requires an explicit store_timeline_id UUID matching the injected Clock. The host retains provenance across Memory instances. An empty store binds to the current Clock UUID. Ports do not gain a mandatory timeline storage method. Timestamps/temporal bounds use AgentTimestamp; gaps and logical configuration use AgentDuration in ns. These shared types are re-exported by far_memory_core. Never silently rescale adapter values or convert absolute timestamps to float. See [migration API changes](clock-migration.md).

Core performs logical expiration before reads and mutations. It schedules physical payload/index deletion separately and retries pending cleanup. Metadata, neighbor and export readers may finish on a pinned generation. Strategies run outside the authoritative commit. Index delivery can lag or fail. Raise on failure so Core can record work for retry or hide a failed reset. The host can call retry_indexing(), rebuild_index() and drain_background(). Core checks liveness around publication and after scoring. Stop joins its worker before UUID reuse on restore. An adapter's put/clear/discard must complete synchronously at the port boundary or provide equivalent fencing for backend work still in flight. Otherwise a delayed remote write could overwrite a later generation. Close backend resources only after Memory stops and all readers complete.

## Conformance

From this checkout or the unpacked source distribution, run `python -m pytest -q tests/test_backend_contract.py`. The [shared suite](../tests/backend_contract.py) is independent of the existing Memory behavioral suite. It tests graph adjacency and temporal candidates, payload immutability and cleanup, publication and rollback, pinned readers and concurrent writers, guarded replacement, index semantics and an integrated rebuild/stale-hit case. The [bindings](../tests/test_backend_contract.py) run it for both adapters.

To exercise another backend, add a pytest module alongside the bindings. Import BackendContract from tests.backend_contract, subclass it with a class name beginning with Test and supply pytest fixtures named store and index returning fresh, isolated instances. Run pytest on that module. Fixture teardown owns resource cleanup. Use backend-specific failure injection as well for durable commits, disconnected clients and restart recovery. Passing these tests establishes the exercised behavior only.

## Candidate backlog

| Candidate | Ports, potential benefit | Transaction, snapshot and unresolved work |
|---|---|---|
| Local persistent engine | UnitOfWork and both repositories; restart persistence | Atomic versions across graph and bytes, reader pins, offline replacement, crash recovery and clock durability |
| Relational graph tables | Same three ports; indexed temporal and adjacency queries | One database transaction across tables, consistent export generation, UUID and payload representation |
| Native graph engine | GraphRepository plus compatible payload repository and UnitOfWork; efficient adjacency | Verify snapshot isolation, original byte retention and guarded replacement on the chosen engine |
| Filesystem or object payloads | PayloadRepository with a coordinating UnitOfWork; large immutable media | Stage versioned objects before atomic manifest publication, retain old versions for readers, reclaim orphans, specify crash recovery |
| Vector search service | SearchIndex and matched strategies; faster similarity candidate selection | Derived only, rebuild after restore, enforce schema separation and fence delayed writes across reused IDs |

The optimization backlog remains temporal interval indexing, heap compaction, maintenance backlog management, more efficient read generations, weight recalculation, snapshot validation complexity and realistic sustained-load testing. Existing measurements concern the supplied reference backend. [Benchmarks](benchmarks.md)
