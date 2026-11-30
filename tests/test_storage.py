from uuid import uuid4

import pytest

from far_memory_core.domain import Pain
from far_memory_core.in_memory import InMemoryUnitOfWork
from far_memory_core.storage import Record


def test_atomic_generations_and_rollback():
    store = InMemoryUnitOfWork()
    old = store.read()
    item = Pain(1, 1, 0.2)
    node = uuid4()
    with pytest.raises(RuntimeError), store.transaction() as tx:
        tx.graph.put(Record.new(node, item, 0))
        tx.payloads.put(node, item)
        assert not store.read().graph.nodes()
        raise RuntimeError("fail before publication")
    with pytest.raises(KeyError):
        store.read().payloads.get(node)
    assert not store.read().graph.nodes()
    with store.transaction() as tx:
        tx.graph.put(Record.new(node, item, 0))
        tx.payloads.put(node, item)
    assert not old.graph.nodes()
    current = store.read()
    assert current.graph.get(node).intensity == 0.2
    assert current.payloads.get(node) == item
    with store.transaction(replace=True):
        pass
    assert current.payloads.get(node) == item
    assert not store.read().graph.nodes()
