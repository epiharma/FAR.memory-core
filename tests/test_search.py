from dataclasses import replace
from uuid import uuid4

import pytest

from far_memory_core.domain import Action, NodeType, Pain, PayloadSchema
from far_memory_core.memory import Memory
from far_memory_core.search import InMemorySearchIndex, SearchQuery, started_in_window


class OctetDistance:
    def encode(self, payload):
        return payload

    def similarity(self, sample, candidate):
        return 1 - abs(sample[0] - candidate[0]) / 255


def test_similarity_only_and_metadata_contracts(clock, config):
    index = InMemorySearchIndex()
    schema = PayloadSchema("octet", 1)
    key = NodeType.ACTION, schema
    device = uuid4()
    with Memory(
        config,
        clock.view,
        search_index=index,
        strategies={key: OctetDistance()},
        time_filter=started_in_window,
    ) as memory:
        a, b, _, other = memory.write_batch(
            [
                Action(0, 0, schema, b"\x00", device),
                Action(4, 4, schema, b"\xff", uuid4()),
                Pain(0, 0, 1),
                Action(4, 4, PayloadSchema("octet", 2), b"\x00", device),
            ]
        )
        before = [memory.get_metadata(n) for n in (a, b)]
        memory.drain_background()
        assert before[0].weight > before[1].weight
        index.put(key, a, b"\x00")
        index.put(key, b, b"\xff")
        index.put(key, other, b"\xff")  # Inject stale/wrong-schema candidates.
        index.put(key, uuid4(), b"\xff")
        query = SearchQuery(
            node_type=NodeType.ACTION, limit=2, payload=b"\xff", payload_schema=schema
        )
        assert [(hit.node.id, hit.similarity) for hit in memory.search(query)] == [
            (b, 1),
            (a, 0),
        ]
        assert [
            h.node.id for h in memory.search(replace(query, min_similarity=0.1))
        ] == [b]
        assert [
            h.node.id for h in memory.search(replace(query, actuator_id=device))
        ] == [a]
        assert memory.search(replace(query, limit=0)) == []
        meta_query = replace(query, payload=None, time_from=0, time_to=4)
        assert [(h.node.id, h.similarity) for h in memory.search(meta_query)] == [
            (a, None)
        ]
        assert [memory.get_metadata(n) for n in (a, b)] == before
        with pytest.raises(KeyError):
            memory.search(replace(query, payload_schema=PayloadSchema("other", 1)))


def test_strategy_score_validation(clock, config):
    class Invalid(OctetDistance):
        def similarity(self, sample, candidate):
            return 1.5

    schema = PayloadSchema("octet", 1)
    key = NodeType.ACTION, schema
    index = InMemorySearchIndex()
    with Memory(
        config, clock.view, strategies={key: Invalid()}, search_index=index
    ) as memory:
        a = memory.write(Action(0, 0, schema, b"x", uuid4()))
        memory.drain_background()
        index.put(key, a, b"x")
        with pytest.raises(ValueError, match="similarity"):
            memory.search(
                SearchQuery(
                    node_type=key[0], limit=1, payload=b"x", payload_schema=schema
                )
            )
