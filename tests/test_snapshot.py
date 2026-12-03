import json
from dataclasses import replace
from uuid import uuid4

import pytest

from far_memory_core.domain import (
    Action,
    Bliss,
    NodeType,
    Pain,
    PayloadSchema,
    SensorySnapshot,
)
from far_memory_core.memory import Memory
from far_memory_core.search import SearchQuery
from far_memory_core.snapshot import InvalidSnapshot
from tests.host_support import restore_memory
from tests.test_search import OctetDistance
from tests.test_writes import FailingStore


def test_portable_roundtrip_offline_clock_and_rebuild(clock, tick, config):
    schema = PayloadSchema("octet", 2)
    items = [
        SensorySnapshot(0, 0, schema, b"\x00\xff", uuid4()),
        Action(0, 1, schema, b"x", uuid4()),
        Pain(1, 1, 0.75),
        Bliss(1, 1, 0.125),
    ]
    memory = Memory(
        config, clock.view, strategies={(NodeType.SENSORY, schema): OctetDistance()}
    )
    with memory:
        ids = memory.write_batch(items)
        tick.time = 3
        memory.retrieve(ids[1])
        metadata = [memory.get_metadata(n) for n in ids]
        graph = [set(memory.get_neighbors(n)) for n in ids]
        data = memory.export_snapshot()
        assert "weight" not in json.loads(data)["nodes"][0]
        with pytest.raises(RuntimeError):
            memory.restore_snapshot(data)
        assert [memory.get_metadata(n) for n in ids] == metadata
    clock.pause()
    assert memory.export_snapshot() == data
    tick.time += 1000
    restored = Memory(
        config, clock.view, strategies={(NodeType.SENSORY, schema): OctetDistance()}
    )
    restored.restore_snapshot(data)
    assert restored.export_snapshot() == data
    clock.start()
    with restored:
        restored.drain_background()
        assert clock.now() == 3
        assert [restored.get_metadata(n) for n in ids] == metadata
        assert [set(restored.get_neighbors(n)) for n in ids] == graph
        query = SearchQuery(
            node_type=NodeType.SENSORY, limit=1, payload_schema=schema, payload=b"\x00"
        )
        assert restored.search(query)[0].node == metadata[0]
        assert [restored.retrieve(n).experience for n in ids] == items


def test_restart_overrides_recompute_weights_only(clock, config):
    memory = Memory(config, clock.view)
    with memory:
        a, b = memory.write_batch([Pain(0, 0, 1), Bliss(1, 1, 1)])
        old = memory.get_metadata(a)
        data = memory.export_snapshot()
    clock.pause()
    fresh = replace(
        config,
        base_weight=3,
        max_propagation_depth=0,
        max_transition_gap_ns=0,
        retrieval_ttl_coefficient_ns=7,
        initial_ttl_coefficient_ns=100,
    )
    memory.restore_snapshot(data, config=fresh)
    with memory:
        assert memory.get_metadata(a) == replace(old, weight=4)
        assert memory.get_neighbors(a)[0].node.id == b
        assert memory.retrieve(a).metadata.expires_at == old.expires_at + 28
        new = memory.write(Pain(2, 2, 1))
        assert not memory.get_neighbors(new)
        assert memory.get_metadata(new).expires_at == 400
        assert json.loads(memory.export_snapshot())["config"]["base_weight"] == 3


def test_bad_documents_preserve_existing_state(clock, config):
    memory = Memory(config, clock.view)
    with memory:
        memory.write_batch([Pain(0, 0, 1), Bliss(0, 0, 0.1)])
        data = memory.export_snapshot()
    clock.pause()
    edits = [
        lambda d: d.update(version=True),
        lambda d: d["config"].pop("max_transition_gap_ns"),
        lambda d: d["nodes"].append(d["nodes"][0]),
        lambda d: d["nodes"][0].update(intensity=1.1),
        lambda d: d["nodes"][0].update(weight=5),
        lambda d: d["nodes"][0].update(expires_at=d["clock"]["elapsed_ns"]),
        lambda d: d["edges"].clear(),
        lambda d: d["edges"].append(d["edges"][0]),
        lambda d: d["edges"][0].update(type="Transition"),
        lambda d: d["edges"][0].update(target=str(uuid4())),
    ]
    for edit in edits:
        doc = json.loads(data)
        edit(doc)
        with pytest.raises(InvalidSnapshot):
            memory.restore_snapshot(json.dumps(doc).encode())
        assert memory.export_snapshot() == data
    with pytest.raises(InvalidSnapshot):
        memory.restore_snapshot(b'{"version":1,"version":1}')


def test_failed_replacement_reverts_clock_and_storage(clock, tick, config):
    store = FailingStore()
    memory = Memory(config, clock.view, unit_of_work=store)
    with memory:
        memory.write(Pain(0, 0, 0.5))
        earlier = memory.export_snapshot()
        tick.time = 3
        memory.write(Bliss(0, 0, 0.9))
        current = memory.export_snapshot()
    with pytest.raises(RuntimeError, match="pause"):
        restore_memory(memory, clock, earlier)
    clock.pause()
    store.fail_next = True
    with pytest.raises(OSError):
        restore_memory(memory, clock, earlier, config=replace(config, base_weight=3))
    assert clock.now() == 3
    assert memory.config == config
    assert memory.export_snapshot() == current


def test_invalid_predecessor_sets_are_rejected(clock, tick, config):
    memory = Memory(config, clock.view)
    with memory:
        early, left, right = memory.write_batch(
            [Pain(0, 0, 0), Pain(1, 1, 0), Bliss(1, 1, 0)]
        )
        tick.time = 1
        target = memory.write(Pain(2, 2, 0))
        data = memory.export_snapshot()
    clock.pause()
    doc = json.loads(data)
    doc["edges"].append(
        {"source": str(early), "target": str(target), "type": "Transition"}
    )
    with pytest.raises(InvalidSnapshot, match="equal end times"):
        memory.restore_snapshot(json.dumps(doc).encode())
    doc = json.loads(data)
    doc["edges"].remove(
        {"source": str(right), "target": str(target), "type": "Transition"}
    )
    assert any(
        e["source"] == str(left) and e["target"] == str(target) for e in doc["edges"]
    )
    with pytest.raises(InvalidSnapshot, match="eligible predecessor"):
        memory.restore_snapshot(json.dumps(doc).encode())
    assert memory.export_snapshot() == data
