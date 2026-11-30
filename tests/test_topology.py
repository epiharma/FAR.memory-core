from uuid import UUID

from far_memory_core.domain import EdgeType, Pain
from far_memory_core.in_memory import InMemoryUnitOfWork
from far_memory_core.storage import Record
from far_memory_core.topology import connect_batch


def append(tx, intervals, gap):
    ids = []
    for start, end in intervals:
        node = UUID(int=len(tx.graph.nodes()) + 1)
        tx.graph.put(Record.new(node, Pain(start, end, 0), 0))
        ids.append(node)
    connect_batch(tx.graph, ids, gap)
    return ids


def edges(tx):
    return {
        (e.source.int, e.target.int, e.type)
        for n in tx.graph.nodes()
        for e in tx.graph.adjacent(n)
    }


def test_boundaries_points_ties_and_latest_end():
    co, tr = EdgeType.COTEMPORAL, EdgeType.TRANSITION
    with InMemoryUnitOfWork().transaction() as tx:
        append(tx, [(0, 2), (1, 2), (2, 2), (2, 3), (2, 2)], 0)
        assert edges(tx) == {
            (1, 2, co),
            (1, 3, tr),
            (2, 3, tr),
            (1, 4, tr),
            (2, 4, tr),
            (1, 5, tr),
            (2, 5, tr),
            (3, 4, co),
            (3, 5, co),
            (4, 5, co),
        }
        append(tx, [(4, 4)], 1)
        assert {(s, t) for s, t, _ in edges(tx) if t == 6} == {(4, 6)}
        append(tx, [(6, 6)], 1)
        assert not tx.graph.adjacent(UUID(int=7))


def test_out_of_order_never_rewrites_history():
    with InMemoryUnitOfWork().transaction() as tx:
        append(tx, [(1, 1), (3, 3)], 3)
        append(tx, [(2, 2)], 3)
        assert edges(tx) == {(1, 2, EdgeType.TRANSITION), (1, 3, EdgeType.TRANSITION)}
