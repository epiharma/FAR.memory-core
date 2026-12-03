import json
from dataclasses import replace
from uuid import uuid4

import pytest
from far_clock import AgentClock, ClockSnapshot, ClockState, ManualTimeSource
from far_contracts import AgentTimestamp

from far_memory_core import InMemoryUnitOfWork, Memory, Pain
from tests.host_support import restore_memory
from tests.test_writes import FailingStore


def test_pause_excludes_physical_gap_and_retrieval_uses_clock(clock, tick, config):
    with Memory(config, clock.view) as memory:
        node = memory.write(Pain(0, 0, 0))
        tick.advance(9)
        clock.pause()
        tick.advance(10**100)
        assert memory.get_metadata(node).created_at == 0
        assert memory.retrieve(node).metadata.expires_at == 12
        assert memory.timeline_id == clock.timeline_id
        assert not any(
            hasattr(memory._clock, name)
            for name in ("start", "pause", "restore", "restoring", "snapshot")
        )
        clock.start()
        tick.advance(2)
        assert memory.get_metadata(node).expires_at == 12
        tick.advance(1)
        with pytest.raises(KeyError):
            memory.retrieve(node)


def test_snapshot_exact_roundtrip_fresh_timeline_and_ns(clock, tick, config):
    memory = Memory(config, clock.view)
    with memory:
        node = memory.write(Pain(1, 2, 0.5))
        tick.advance(3)
        original = memory.get_metadata(node)
        saved = memory.export_snapshot()
    doc = json.loads(saved)
    assert doc["version"] == 2 and doc["time_unit"] == "ns"
    assert doc["clock"] == {"timeline_id": str(clock.timeline_id), "elapsed_ns": 3}
    fresh_source = ManualTimeSource(10**100)
    fresh = AgentClock(fresh_source)
    fresh.restore(ClockSnapshot(1, clock.timeline_id, AgentTimestamp(3)))
    restored = Memory(config, fresh.view)
    restored.restore_snapshot(saved)
    assert fresh.state is ClockState.PAUSED
    assert restored.export_snapshot() == saved
    with restored:
        assert restored.get_metadata(node) == original


@pytest.mark.parametrize(
    "mutation", ["v1", "float", "bool", "negative", "uuid", "clock", "unit"]
)
def test_snapshot_rejection_is_atomic_and_never_mutates_clock(clock, config, mutation):
    memory = Memory(config, clock.view)
    with memory:
        memory.write(Pain(0, 0, 1))
        saved = memory.export_snapshot()
    clock.pause()
    before_clock = clock.snapshot()
    document = json.loads(saved)
    if mutation == "v1":
        document = {"version": 1, "clock": 0, "nodes": [], "edges": [], "config": {}}
    elif mutation in ("float", "bool", "negative"):
        document["nodes"][0]["started_at"] = {
            "float": 0.0,
            "bool": False,
            "negative": -1,
        }[mutation]
    elif mutation == "uuid":
        document["clock"]["timeline_id"] = str(uuid4())
    elif mutation == "clock":
        document["clock"]["elapsed_ns"] = 1
    else:
        document["time_unit"] = "seconds"
    with pytest.raises(ValueError):
        memory.restore_snapshot(json.dumps(document).encode())
    assert clock.snapshot() == before_clock
    assert memory.export_snapshot() == saved


def test_store_timeline_must_be_explicit_and_match(clock, config):
    store = InMemoryUnitOfWork()
    memory = Memory(config, clock.view, unit_of_work=store)
    with memory:
        memory.write(Pain(0, 0, 1))
        saved = memory.export_snapshot()
    for identity in (None, uuid4(), "bad"):
        with pytest.raises(ValueError):
            Memory(config, clock.view, unit_of_work=store, store_timeline_id=identity)
        assert memory.export_snapshot() == saved
    attached = Memory(
        config, clock.view, unit_of_work=store, store_timeline_id=clock.timeline_id
    )
    assert attached.export_snapshot() == saved


def test_identity_drift_fails_before_expiring_store(config):
    owner = AgentClock(ManualTimeSource())
    store = InMemoryUnitOfWork()
    memory = Memory(config, owner.view, unit_of_work=store)
    with memory:
        node = memory.write(Pain(0, 0, 0))
        before = store.read().graph.get(node)
        owner.restore(ClockSnapshot(1, uuid4(), AgentTimestamp(100)))
        with pytest.raises(RuntimeError, match="timeline"):
            memory.collect_garbage()
        assert store.read().graph.get(node) == before


def test_host_compensates_after_memory_failure_and_can_retry(clock, tick, config):
    store = FailingStore()
    memory = Memory(config, clock.view, unit_of_work=store)
    with memory:
        first = memory.write(Pain(0, 0, 0))
        checkpoint = memory.export_snapshot()
        tick.advance(3)
        second = memory.write(Pain(1, 1, 0))
        current = memory.export_snapshot()
    clock.pause()
    store.fail_next = True
    with pytest.raises(OSError):
        restore_memory(memory, clock, checkpoint, config=replace(config, base_weight=2))
    assert clock.now() == 3 and memory.export_snapshot() == current
    restore_memory(memory, clock, checkpoint)
    assert clock.now() == 0 and memory.export_snapshot() == checkpoint
    with memory:
        assert memory.get_metadata(first)
        with pytest.raises(KeyError):
            memory.get_metadata(second)


def test_time_mismatch_does_not_expire_previous_state(clock, config):
    store = InMemoryUnitOfWork()
    memory = Memory(config, clock.view, unit_of_work=store)
    with memory:
        node = memory.write(Pain(0, 0, 0))
        saved = memory.export_snapshot()
    before = store.read().graph.get(node)
    queue = list(memory._deadlines._heap)
    clock.pause()
    clock.restore(ClockSnapshot(1, clock.timeline_id, AgentTimestamp(100)))
    with pytest.raises(ValueError, match="time"):
        memory.restore_snapshot(saved)
    assert store.read().graph.get(node) == before
    assert memory._deadlines._heap == queue
    assert clock.now() == 100


@pytest.mark.parametrize(
    "field", ["started_at", "ended_at", "created_at", "expires_at"]
)
@pytest.mark.parametrize("invalid", [True, 1.0, -1, None])
def test_metadata_requires_integer_ns(clock, config, field, invalid):
    with Memory(config, clock.view) as memory:
        node = memory.write(Pain(0, 0, 0))
        metadata = memory.get_metadata(node)
        with pytest.raises(ValueError):
            replace(metadata, **{field: invalid})


def test_invalid_readonly_clock_cannot_consume_expiration_queue(clock, config):
    class FaultyClock:
        timeline_id = clock.timeline_id
        sample = 0

        def now(self):
            return self.sample

    port = FaultyClock()
    store = InMemoryUnitOfWork()
    with Memory(config, port, unit_of_work=store) as memory:
        node = memory.write(Pain(0, 0, 0))
        before = store.read().graph.get(node)
        queue = list(memory._deadlines._heap)
        for sample in (False, 1.5, -1, float("nan"), float("inf")):
            port.sample = sample
            with pytest.raises(ValueError):
                memory.collect_garbage()
            assert store.read().graph.get(node) == before
            assert memory._deadlines._heap == queue
        port.sample = 0
