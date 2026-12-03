from threading import Event
from uuid import uuid4

from far_memory_core.domain import NodeType, PayloadSchema, SensorySnapshot
from far_memory_core.memory import Memory
from far_memory_core.search import InMemorySearchIndex, SearchQuery
from tests.test_search import OctetDistance


def test_failed_index_retry_and_rebuild(clock, config):
    class Flaky(InMemorySearchIndex):
        broken = True

        def put(self, key, node, encoded):
            if self.broken:
                raise RuntimeError("index unavailable")
            super().put(key, node, encoded)

    index = Flaky()
    schema = PayloadSchema("octet", 1)
    key = NodeType.SENSORY, schema
    query = SearchQuery(node_type=key[0], limit=3, payload_schema=schema, payload=b"x")
    with Memory(
        config, clock.view, strategies={key: OctetDistance()}, search_index=index
    ) as memory:
        item = SensorySnapshot(0, 0, schema, b"x", uuid4())
        node = memory.write(item)
        assert memory.retrieve(node).experience == item
        before = memory.get_metadata(node)
        memory.drain_background()
        assert memory.search(query) == []
        assert memory.search(SearchQuery(node_type=key[0], limit=1))[0].node == before
        index.broken = False
        memory.retry_indexing()
        memory.drain_background()
        assert memory.search(query)[0].node == before
        index.clear()
        assert not memory.search(query)
        memory.rebuild_index()
        memory.drain_background()
        assert memory.search(query)[0].node == before


def test_expired_during_encoding_and_stale_candidate(clock, tick, config):
    entered, finish = Event(), Event()

    class Blocked(OctetDistance):
        def encode(self, payload):
            if payload == b"x":
                entered.set()
                assert finish.wait(3)
            return payload

    schema = PayloadSchema("byte", 1)
    key = NodeType.SENSORY, schema
    index = InMemorySearchIndex()
    query = SearchQuery(node_type=key[0], limit=1, payload_schema=schema, payload=b"y")
    with Memory(
        config, clock.view, strategies={key: Blocked()}, search_index=index
    ) as memory:
        node = memory.write(SensorySnapshot(0, 0, schema, b"x", uuid4()))
        try:
            assert entered.wait(3)
            assert memory.get_metadata(node).id == node
            assert not memory.search(query)
            tick.time = 10
        finally:
            finish.set()
        memory.drain_background()
        assert not list(index.search(key, b"y", OctetDistance()))
        index.put(key, node, b"y")
        assert not memory.search(query)
