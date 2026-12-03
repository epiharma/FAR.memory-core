from contextlib import contextmanager
from dataclasses import replace
from uuid import uuid4

import pytest

from far_memory_core import (
    Action,
    InMemorySearchIndex,
    InMemoryUnitOfWork,
    Memory,
    NodeType,
    PayloadSchema,
    SearchQuery,
)
from tests.test_search import OctetDistance
from tests.test_writes import FailingStore


def test_failed_retrieval_cannot_reinforce(clock, config, tick):
    store = FailingStore()
    with Memory(config, clock.view, unit_of_work=store) as memory:
        node = memory.write(Action(0, 0, PayloadSchema("cmd", 1), b"x", uuid4()))
        before = memory.get_metadata(node)
        store.fail_next = True
        with pytest.raises(OSError):
            memory.retrieve(node)
        assert memory.get_metadata(node) == before
        tick.time = before.expires_at
        with pytest.raises(KeyError):
            memory.retrieve(node)


def test_integer_reinforcement_preserves_precision_and_rollback(clock, config):
    store = FailingStore()
    with Memory(
        replace(
            config, initial_ttl_coefficient_ns=10**1000, retrieval_ttl_coefficient_ns=1
        ),
        clock.view,
        unit_of_work=store,
    ) as memory:
        node = memory.write(Action(0, 0, PayloadSchema("cmd", 1), b"x", uuid4()))
        before = memory.get_metadata(node)
        assert memory.retrieve(node).metadata.expires_at == before.expires_at + 1
        current = memory.get_metadata(node)
        store.fail_next = True
        with pytest.raises(OSError):
            memory.retrieve(node)
        assert memory.get_metadata(node) == current


def test_failed_physical_cleanup_can_retry_after_strict_expiry(clock, config, tick):
    class FlakyStore(InMemoryUnitOfWork):
        fail_cleanup = False

        @contextmanager
        def transaction(self, *, replace=False):
            with super().transaction(replace=replace) as tx:
                yield tx
                if self.fail_cleanup and not tx.graph.nodes():
                    # Expiration leaves the payload physically present. Fail its removal.
                    try:
                        tx.payloads.get(node)
                    except KeyError:
                        self.fail_cleanup = False
                        raise OSError("payload cleanup failure") from None

    store = FlakyStore()
    with Memory(config, clock.view, unit_of_work=store) as memory:
        item = Action(0, 0, PayloadSchema("cmd", 1), b"x", uuid4())
        node = memory.write(item)
        store.fail_cleanup = True
        tick.time = 10
        with pytest.raises(KeyError):
            memory.retrieve(node)
        memory.drain_background()
        assert store.read().payloads.get(node) == item
        assert not memory.search(SearchQuery(node_type=NodeType.ACTION, limit=1))
        memory.collect_garbage()
        memory.drain_background()
        with pytest.raises(KeyError):
            store.read().payloads.get(node)


def test_failed_index_reset_hides_prior_generation(clock, config):
    class BrokenReset(InMemorySearchIndex):
        broken = False

        def clear(self):
            if self.broken:
                raise RuntimeError("index unavailable")
            super().clear()

    index = BrokenReset()
    schema = PayloadSchema("octet", 1)
    query = SearchQuery(
        node_type=NodeType.ACTION, limit=1, payload=b"x", payload_schema=schema
    )
    with Memory(
        config,
        clock.view,
        search_index=index,
        strategies={(NodeType.ACTION, schema): OctetDistance()},
    ) as memory:
        node = memory.write(Action(0, 0, schema, b"x", uuid4()))
        memory.drain_background()
        before = memory.get_metadata(node)
        index.broken = True
        memory.rebuild_index()
        memory.drain_background()
        assert not memory.search(query)
        index.broken = False
        memory.retry_indexing()
        memory.drain_background()
        assert memory.search(query)[0].node == before
