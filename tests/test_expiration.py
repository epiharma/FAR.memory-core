from contextlib import contextmanager
from dataclasses import replace
from threading import Event
from uuid import uuid4

import pytest

from far_memory_core.domain import Action, Bliss, Pain, PayloadSchema
from far_memory_core.in_memory import InMemoryUnitOfWork
from far_memory_core.memory import Memory
from tests.test_writes import FailingStore


def action(t):
    return Action(t, t, PayloadSchema("cmd", 1), b"x", uuid4())


def test_strict_fragmentation_and_stale_deadlines(clock, tick, config):
    store = InMemoryUnitOfWork()
    with Memory(config, clock.view, unit_of_work=store) as memory:
        a, bridge, pain = memory.write_batch([action(0), action(1), Pain(2, 2, 1)])
        assert memory.get_metadata(a).weight == 1.25
        memory.retrieve(a)
        updated = memory.retrieve(a).metadata
        tick.time = 13
        assert memory.get_metadata(a) == updated
        tick.time = 15
        with pytest.raises(KeyError):
            memory.retrieve(bridge)
        assert not memory.get_neighbors(a)
        assert not memory.get_neighbors(pain)
        assert memory.get_metadata(a) == replace(updated, weight=1)
        assert memory.get_metadata(pain).weight == 2
        memory.write(Bliss(1, 1, 1))
        with pytest.raises(KeyError):
            memory.get_neighbors(bridge)
        memory.drain_background()
        with pytest.raises(KeyError):
            store.read().payloads.get(bridge)


def test_atomic_due_batch_and_expiry_commit_failure(clock, tick, config):
    store = FailingStore()
    with Memory(config, clock.view, unit_of_work=store) as memory:
        ids = memory.write_batch([action(0), action(0), action(0)])
        tick.time = 10
        store.fail_next = True
        with pytest.raises(OSError):
            memory.get_metadata(ids[0])
        assert set(store.read().graph.nodes()) == set(ids)
        with pytest.raises(KeyError):
            memory.get_metadata(ids[0])
        assert not store.read().graph.nodes()
        new = memory.write(Pain(0, 0, 1))
        assert not memory.get_neighbors(new)


def test_ordinary_bridge_changes_weight_without_granting_ttl(clock, config):
    with Memory(replace(config, max_transition_gap_ns=0), clock.view) as memory:
        source, affect = memory.write_batch([action(0), Pain(2, 2, 1)])
        before = memory.get_metadata(source)
        memory.write(replace(action(0), ended_at=3))
        assert memory.get_metadata(source) == replace(before, weight=1.25)
        assert memory.get_metadata(affect).expires_at == 20


def test_background_gc_runs_without_public_reads(clock, tick, config):
    reclaimed = Event()

    class NotifyingStore(InMemoryUnitOfWork):
        @contextmanager
        def transaction(self, *, replace=False):
            with super().transaction(replace=replace) as tx:
                yield tx
            view = self.read()
            if tick.time >= 10 and not view.graph.nodes():
                try:
                    view.payloads.get(node)
                except KeyError:
                    reclaimed.set()

    store = NotifyingStore()
    with Memory(
        replace(config, gc_interval_seconds=0.01), clock.view, unit_of_work=store
    ) as memory:
        node = memory.write(action(0))
        tick.time = 10
        assert reclaimed.wait(3)
