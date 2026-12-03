from dataclasses import replace
from itertools import combinations
from math import inf
from random import Random
from uuid import UUID

from far_memory_core.config import MemoryConfig
from far_memory_core.domain import Action, EdgeType, Pain, PayloadSchema
from far_memory_core.in_memory import InMemoryUnitOfWork
from far_memory_core.storage import Edge, Record
from far_memory_core.weight import recalculate

CONFIG = MemoryConfig(
    initial_ttl_coefficient_ns=10,
    retrieval_ttl_coefficient_ns=2,
    propagation_ttl_coefficient_ns=3,
    max_transition_gap_ns=1,
    gc_interval_seconds=100,
)


def test_random_graphs_against_all_pairs_reference():
    rng = Random(86321)
    for count in range(1, 12):
        ids = [UUID(int=i + 1) for i in range(count)]
        lengths = [[0 if i == j else inf for j in range(count)] for i in range(count)]
        with InMemoryUnitOfWork().transaction() as tx:
            for i, node in enumerate(ids):
                item = (
                    Pain(i, i, 0.75)
                    if i % 2 == 0
                    else Action(i, i, PayloadSchema("cmd", 1), b"", node)
                )
                tx.graph.put(Record.new(node, item, 0))
            for i, j in combinations(range(count), 2):
                if rng.random() < 0.4:
                    tx.graph.link(Edge(ids[i], ids[j], rng.choice(list(EdgeType))))
                    lengths[i][j] = lengths[j][i] = 1
            for k in range(count):
                for i in range(count):
                    for j in range(count):
                        lengths[i][j] = min(
                            lengths[i][j], lengths[i][k] + lengths[k][j]
                        )
            for depth in (0, 1, 2, count):
                recalculate(tx.graph, ids, replace(CONFIG, max_propagation_depth=depth))
                for i, node in enumerate(ids):
                    expected = 1 + sum(
                        0.75 * 0.5**d
                        for j, d in enumerate(lengths[i])
                        if j % 2 == 0 and d <= depth
                    )
                    assert tx.graph.get(node).metadata.weight == expected
