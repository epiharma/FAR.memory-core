# FAR Memory Core

A Python implementation of revision 3 of the FAR Memory design. Each sensory fragment, dispatched primitive command, Pain occurrence, or Bliss occurrence has its own identity and expiration deadline. Memory owns the temporal graph, calculates weights from live affective neighbors, and extends retention on a successful content retrieval.

## Run locally

From the repository root, with Python 3.11 or later:

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
python examples/smoke.py
```

The package has no runtime dependencies outside Python's standard library. The smoke example uses an experimental TOML configuration and an injected clock.

## Record and retrieve experience

```python
from uuid import uuid4

from far_memory_core import (
    AgentClock, Memory, MemoryConfig, NodeType, Pain, PayloadSchema,
    SearchQuery, SensorySnapshot,
)

config = MemoryConfig.from_toml("examples/experimental.toml")
clock = AgentClock()
clock.resume()
sensor = uuid4()
schema = PayloadSchema("pcm-fragment", 1)

with Memory(config, clock) as memory:
    time = clock.now()
    fragment, pain = memory.write_batch([
        SensorySnapshot(time, time, schema, b"\x00\x40", sensor),
        Pain(time, time, 0.6),
    ])
    hits = memory.search(SearchQuery(node_type=NodeType.SENSORY, sensor_id=sensor, limit=1))
    metadata = memory.get_metadata(fragment)
    neighbors = memory.get_neighbors(fragment)
    full_node = memory.retrieve(fragment)
    snapshot_bytes = memory.export_snapshot()

clock.pause()
restored = Memory(config, clock)
restored.restore_snapshot(snapshot_bytes)
clock.resume()
with restored:
    assert restored.get_metadata(fragment).id == fragment
```

Inject the agent's shared clock wherever experience is timestamped. The host owns pause and resume. A Memory context starts and stops its workers. The batch result preserves input order. Metadata, neighbors, search results, and exported snapshots can be inspected without extending retention. A successful `retrieve` returns the experience and its reinforced metadata.

## Configuration

Supply the initial, retrieval, and propagation TTL coefficients, the maximum transition gap, and the GC polling interval explicitly. All five are measured in seconds. The approved weight defaults are base weight 1.0, affective decay factor 0.5, and traversal depth 10. The example file sets all eight parameters. Its retention and gap settings are experimental.

Load a validated `MemoryConfig` at startup. For a configuration change between runs, call `restore_snapshot(data, config=new_config)` while offline. Memory recalculates weights using the supplied configuration. Existing deadlines and edges survive the change.

## Similarity search

Pass a `strategies` mapping to `Memory`, keyed by `(NodeType, PayloadSchema)`. A strategy implements `encode(payload: bytes) -> bytes` and `similarity(sample: bytes, candidate: bytes) -> float`. The latter compares encoded values and returns a score in [0, 1]. Strategies must support concurrent use by searches and the indexing worker. Schema versions match exactly in this binding. Metadata-only searches require no strategy.

Similarity indexing runs after commit. Use `retry_indexing()` after recovering a failed index or strategy, or `rebuild_index()` after losing the index. Both schedule background work. `drain_background()` waits for work already queued. For time-bounded searches, pass a `time_filter` policy to the constructor. The included `started_in_window` policy selects experience starts in a half-open window.

## Validation and integration

The [implementation handoff](docs/implementation.md) maps design sections to code and tests, records the local binding decisions, and lists open integration contracts. The [validation record](docs/validation.md) gives the commands and results for this working tree.

## Using Custom Storage Backends

The host passes one transactional graph/payload store and a separately rebuildable search index to the existing constructor. This example runs from the project or unpacked source distribution with the wheel installed.

```python
from far_memory_core import AgentClock, InMemorySearchIndex, InMemoryUnitOfWork, Memory, MemoryConfig, Pain

config = MemoryConfig.from_toml("examples/experimental.toml")
clock = AgentClock()
clock.resume()
with Memory(config, clock, unit_of_work=InMemoryUnitOfWork(), search_index=InMemorySearchIndex()) as memory:
    node = memory.write(Pain(0, 0, 0.5))
    assert memory.get_metadata(node).id == node
clock.pause()
```

For an independently implemented store and index, run `python -I examples/custom_storage.py` with the installed package. The example exercises all six consumer operations, search indexing, snapshot replacement and logical expiration. Adapter authors can run the same contract tests used for the reference backend. [Adapter contracts and conformance instructions](docs/storage-adapters.md)
