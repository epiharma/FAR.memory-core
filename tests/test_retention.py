from uuid import uuid4

from far_memory_core.config import MemoryConfig
from far_memory_core.domain import Action, Bliss, Pain, PayloadSchema
from far_memory_core.in_memory import InMemoryUnitOfWork
from far_memory_core.retention import initialize_batch, reinforce
from far_memory_core.storage import Record
from far_memory_core.topology import connect_batch
from far_memory_core.weight import recalculate


def test_separate_credits_and_retrieval():
    cfg = MemoryConfig(
        initial_ttl_coefficient_ns=10,
        retrieval_ttl_coefficient_ns=2,
        propagation_ttl_coefficient_ns=4,
        max_transition_gap_ns=1,
        gc_interval_seconds=100,
    )
    with InMemoryUnitOfWork().transaction() as tx:

        def add(*items):
            ids = [uuid4() for _ in items]
            for node, item in zip(ids, items, strict=True):
                tx.graph.put(Record.new(node, item, 0))
            connect_batch(tx.graph, ids, 1)
            recalculate(tx.graph, tx.graph.nodes(), cfg)
            initialize_batch(tx.graph, ids, 0, cfg)
            return [tx.graph.get(n).metadata for n in ids]

        (old,) = add(Action(0, 0, PayloadSchema("cmd", 1), b"", uuid4()))
        pain, bliss = add(Pain(0, 0, 1), Bliss(0, 0, 0.5))
        assert old.expires_at == 10
        assert (pain.expires_at, bliss.expires_at) == (23, 20)
        assert tx.graph.get(old.id).metadata.expires_at == 13
        add(Action(0, 0, PayloadSchema("cmd", 1), b"", uuid4()))
        assert tx.graph.get(old.id).metadata.expires_at == 13
        reinforce(tx.graph, old.id, cfg)
        assert tx.graph.get(old.id).metadata.expires_at == 17
