from contextlib import contextmanager
from itertools import permutations
from uuid import uuid4

import pytest

from far_memory_core.domain import Action, Bliss, Pain, PayloadSchema, SensorySnapshot
from far_memory_core.in_memory import InMemoryUnitOfWork
from far_memory_core.memory import Memory


class FailingStore(InMemoryUnitOfWork):
    fail_next = False

    @contextmanager
    def transaction(self, *, replace=False):
        with super().transaction(replace=replace) as tx:
            yield tx
            if self.fail_next:
                self.fail_next = False
                raise OSError("injected commit failure")


def test_batch_order_equivalence(clock, config):
    schema = PayloadSchema("octets", 1)
    items = [
        Action(0, 1, schema, b"x", uuid4()),
        Pain(1, 1, 0.2),
        Bliss(1, 1, 0.5),
        SensorySnapshot(2, 2, schema, b"y", uuid4()),
    ]
    baseline = None
    for order in permutations(items):
        store = InMemoryUnitOfWork()
        with Memory(config, clock.view, unit_of_work=store) as memory:
            ids = memory.write_batch(order)
            graph = store.read().graph
            mapping = dict(zip(ids, (item.type for item in order), strict=True))
            values = {
                mapping[n]: (
                    graph.get(n).metadata.weight,
                    graph.get(n).metadata.expires_at,
                )
                for n in ids
            }
            edges = {
                (
                    mapping[n],
                    mapping[e.other(n)],
                    e.type,
                    e.source == n if e.type == "Transition" else None,
                )
                for n in ids
                for e in graph.adjacent(n)
            }
            if baseline is None:
                baseline = values, edges
            assert baseline == (values, edges)


def test_failed_single_and_batch_publish_nothing(clock, config):
    store = FailingStore()
    with Memory(config, clock.view, unit_of_work=store) as memory:
        original = memory.write(Pain(0, 0, 0.4))
        row = store.read().graph.get(original)
        for items in ([Bliss(1, 1, 1)], [Pain(1, 1, 1), Bliss(1, 1, 1)]):
            store.fail_next = True
            with pytest.raises(OSError):
                memory.write_batch(items)
            assert set(store.read().graph.nodes()) == {original}
            assert store.read().graph.get(original) == row
            assert not store.read().graph.adjacent(original)
        with pytest.raises(ValueError):
            memory.write_batch([Pain(1, 1, 1), None])
