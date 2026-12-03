"""Inherit BackendContract and supply fresh store and index fixtures."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from threading import Event
from uuid import UUID

import pytest
from far_clock import AgentClock, ManualTimeSource

from far_memory_core import Edge, EdgeType, NodeType, Pain, PayloadSchema, Record

A, B = UUID(int=1), UUID(int=2)
ITEM = Pain(0, 0, 1)
ROW = Record.new(A, ITEM, 0)


def insert(tx, node=A):
    tx.graph.put(Record.new(node, ITEM, 0))
    tx.payloads.put(node, ITEM)


class BackendContract:
    def test_graph(self, store):
        with store.transaction() as tx:
            insert(tx)
            insert(tx, B)
            edge = Edge(A, B, EdgeType.COTEMPORAL)
            tx.graph.link(edge)
            tx.graph.link(edge)
            tx.graph.put(
                replace(ROW, metadata=replace(ROW.metadata, weight=3, expires_at=7))
            )
        graph = store.read().graph
        assert set(graph.nodes()) == {A, B}
        assert set(graph.temporal_candidates(0, 0, 0)) >= {A, B}
        assert set(graph.temporal_candidates(1, 1, 1)) >= {A, B}
        assert list(graph.adjacent(A)) == list(graph.adjacent(B)) == [edge]
        assert (graph.get(A).metadata.weight, graph.get(A).metadata.expires_at) == (
            3,
            7,
        )
        with store.transaction() as tx:
            tx.graph.remove(A)
        assert not store.read().graph.adjacent(B)
        assert list(graph.adjacent(B)) == [edge]

    def test_payload_and_cleanup(self, store):
        with store.transaction() as tx:
            insert(tx)
        old = store.read()
        with pytest.raises(ValueError), store.transaction() as tx:
            tx.payloads.put(A, Pain(1, 1, 0))
        with store.transaction() as tx:
            tx.graph.remove(A)
        assert store.read().payloads.get(A) == ITEM
        with store.transaction() as tx:
            tx.payloads.discard(A)
            tx.payloads.discard(A)
        with pytest.raises(KeyError):
            store.read().payloads.get(A)
        assert old.payloads.get(A) == ITEM

    def test_atomic_replacement_and_rollback(self, store):
        with store.transaction() as tx:
            insert(tx)
        old = store.read()
        with pytest.raises(OSError), store.transaction(replace=True) as tx:
            assert not tx.graph.nodes()
            insert(tx, B)
            raise OSError("abort staged replacement")
        assert set(store.read().graph.nodes()) == {A}
        with pytest.raises(KeyError):
            store.read().payloads.get(B)
        with store.transaction(replace=True) as tx:
            insert(tx, B)
        current = store.read()
        assert set(current.graph.nodes()) == {B} and current.payloads.get(B) == ITEM
        with pytest.raises(KeyError):
            current.payloads.get(A)
        assert set(old.graph.nodes()) == {A} and old.payloads.get(A) == ITEM

    def test_publication_guard_failure(self, store):
        @contextmanager
        def fail():
            yield
            raise OSError("guard exit")

        with store.transaction() as tx:
            insert(tx)
        with pytest.raises(OSError), store.transaction(replace=True) as tx:
            assert tx.guard_publication is not None, "guarded restore profile"
            tx.guard_publication(fail())
            insert(tx, B)
        view = store.read()
        assert set(view.graph.nodes()) == {A} and view.payloads.get(A) == ITEM
        with pytest.raises(KeyError):
            view.payloads.get(B)

    def test_reader_visibility_and_multiple_writers(self, store):
        staged, release, attempting = Event(), Event(), Event()

        def first():
            with store.transaction() as tx:
                insert(tx)
                staged.set()
                assert release.wait(5)

        def second():
            attempting.set()
            with store.transaction() as tx:
                assert tx.graph.get(A) == ROW and tx.payloads.get(A) == ITEM
                insert(tx, B)

        with ThreadPoolExecutor(3) as pool:
            one = pool.submit(first)
            try:
                assert staged.wait(5)
                two = pool.submit(second)
                assert attempting.wait(5)
                view = pool.submit(store.read).result(5)
                assert not view.graph.nodes()
                with pytest.raises(KeyError):
                    view.payloads.get(A)
            finally:
                release.set()
            one.result(5)
            two.result(5)
        assert not view.graph.nodes() and set(store.read().graph.nodes()) == {A, B}

    def test_index(self, index):
        class Match:
            def encode(self, data):
                return data

            def similarity(self, sample, candidate):
                return float(sample == candidate)

        key = NodeType.ACTION, PayloadSchema("bytes", 1)
        other = NodeType.SENSORY, key[1]
        index.put(key, A, b"x")
        index.put(key, A, b"y")
        index.put(other, B, b"y")
        assert list(index.search(key, b"y", Match())) == [(A, 1)]
        index.discard(A)
        index.discard(A)
        assert not list(index.search(key, b"y", Match()))
        index.clear()
        assert not list(index.search(other, b"y", Match()))
        index.put(key, B, b"x")
        assert list(index.search(key, b"x", Match())) == [(B, 1)]

    def test_index_rebuild_and_stale_candidate(self, store, index):
        from far_memory_core import (
            Action,
            Memory,
            MemoryConfig,
            SearchQuery,
        )

        class Match:
            def encode(self, payload):
                return payload

            def similarity(self, sample, candidate):
                return float(sample == candidate)

        schema = PayloadSchema("octet", 1)
        key = NodeType.ACTION, schema
        tick = ManualTimeSource()
        clock = AgentClock(tick)
        clock.start()
        cfg = MemoryConfig(
            initial_ttl_coefficient_ns=10,
            retrieval_ttl_coefficient_ns=1,
            propagation_ttl_coefficient_ns=1,
            max_transition_gap_ns=1,
            gc_interval_seconds=1000,
        )
        query = SearchQuery(
            node_type=key[0], payload_schema=schema, payload=b"x", limit=1
        )
        with Memory(
            cfg,
            clock.view,
            unit_of_work=store,
            search_index=index,
            strategies={key: Match()},
        ) as memory:
            n = memory.write(Action(0, 0, schema, b"x", A))
            meta = memory.get_metadata(n)
            memory.drain_background()
            index.clear()
            assert memory.search(query) == []
            memory.rebuild_index()
            memory.drain_background()
            assert [r.node for r in memory.search(query)] == [meta]
            tick.advance(meta.expires_at - tick.now_ns())
            memory.collect_garbage()
            memory.drain_background()
            index.put(key, n, b"x")
            assert memory.search(query) == []
