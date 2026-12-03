# FAR Memory Core

Memory records SensorySnapshot, Action, Pain and Bliss occurrences in a temporal graph. It owns graph-derived weights, additive retention, strict logical expiration, transactional graph/payload storage and rebuildable similarity indexing.

Logical time uses **nonnegative integer nanoseconds** on the host's authoritative timeline. Memory consumes the actual read-only `far_contracts.Clock`. The runtime dependency is `far-contracts==0.1.0.dev0`; FAR.clock is development/example infrastructure.

## Run locally

Supply the matching private/local contracts and clock artifacts, then install `.[dev]` and run `python -m pytest -q`. The development extra includes FAR.clock. The examples use ManualTimeSource and run on platforms without a production SystemTimeSource backend.

```python
from uuid import uuid4
from far_clock import AgentClock, ManualTimeSource
from far_memory_core import Memory, MemoryConfig, Pain, SensorySnapshot, PayloadSchema

source = ManualTimeSource()
owner = AgentClock(source)
owner.start()
config = MemoryConfig.from_toml("examples/experimental.toml")
memory = Memory(config, owner.view)
with memory:
    now = owner.view.now()
    fragment, pain = memory.write_batch(
        [
            SensorySnapshot(now, now, PayloadSchema("pcm", 1), b"sample", uuid4()),
            Pain(now, now, 0.5),
        ]
    )
    metadata = memory.get_metadata(fragment)
    content = memory.retrieve(fragment)

# This example has one host and no concurrent consumers.
owner.pause()
clock_checkpoint = owner.snapshot()
data = memory.export_snapshot()
fresh = AgentClock(ManualTimeSource())
fresh.restore(clock_checkpoint)
restored = Memory(config, fresh.view)
restored.restore_snapshot(data)
assert restored.export_snapshot() == data
```

The host owns Clock start/pause/restore and the quiescent restoration barrier. Memory restores only its own state, requires exact snapshot timeline/time equality with the already-restored Clock, and never mutates Clock. A failed Memory restore retains its preceding state. Host-level Clock rollback and full-agent coordinated restoration remain future FAR.core responsibilities.

## Public operations and configuration

`write`, `write_batch`, `search`, `get_metadata`, `get_neighbors` and `retrieve` retain their capabilities. Only successful content retrieval reinforces that node's TTL. Metadata, neighbors, search, indexing and export do not reinforce retention. Memory's context starts/stops its maintenance workers independently of Clock lifecycle.

Configuration supplies `initial_ttl_coefficient_ns`, `retrieval_ttl_coefficient_ns`, `propagation_ttl_coefficient_ns`, `max_transition_gap_ns`, and the operational `gc_interval_seconds`. Weight defaults remain base 1.0, decay 0.5 and depth 10. Duration coefficients/gap remain explicit experimental settings. The bundled values preserve their previous physical durations.

TTL formulas are unchanged. Exact rational duration calculations aggregate all applicable reinforcement contributions per node/operation, then round upward to integer ns once. Zero stays zero. Absolute timestamps and deadlines remain integers. Weight, intensity and similarity remain floating-point quantities.

Snapshot schema v2 contains exact integer times, effective configuration and timeline identity. Schema v1 is rejected atomically; there is no legacy conversion. The former local Memory AgentClock has been removed. [Migration design and public API changes](docs/clock-migration.md)

## Storage and search extension points

Pass `unit_of_work`, `search_index`, `strategies` and optional `time_filter` to the constructor. Graph/payload transactions and immutable pinned generations remain separate from the derived SearchIndex. The default backend is optional. A nonempty store attachment requires `store_timeline_id` matching the injected Clock; the host retains that provenance when reusing the store.

```python
from examples.custom_storage import ExampleStore, ExampleIndex
from far_clock import AgentClock, ManualTimeSource
from far_memory_core import Memory, MemoryConfig

owner = AgentClock(ManualTimeSource())
owner.start()
config = MemoryConfig.from_toml("examples/experimental.toml")
store = ExampleStore()
with Memory(
    config, owner.view, unit_of_work=store, search_index=ExampleIndex()
) as memory:
    assert memory.timeline_id == owner.timeline_id
owner.pause()
```

Similarity strategies are registered by `(NodeType, PayloadSchema)`, compare encoded immutable bytes and return [0,1] scores. Exact schema versions match; ranking uses similarity. Indexing is eventual and rebuildable, with retry and liveness filtering. Time-bounded searches keep their injected policy; `started_in_window` selects starts in a half-open window.

Run `python examples/smoke.py`, `python examples/custom_storage.py` and `python -m pytest -q tests/test_backend_contract.py`. Both reference and independent adapters share the conformance suite. [Storage adapter guide](docs/storage-adapters.md)

## Evidence and handoff

- [Assessment and approved D1–D5 decisions](docs/clock-migration-assessment.md)
- [Migration design, configuration and integration handoff](docs/clock-migration.md)
- [Executed validation, benchmark comparison and readiness](docs/clock-migration-validation.md)

Earlier implementation/audit/benchmark documents preserve the seconds-based history. Production deployment, native suspend validation, sensor time mapping and full-agent recovery are outside this migration's verified integration scope.
