import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import FrozenInstanceError, replace
from threading import Event
from uuid import UUID

import pytest

from far_memory_core import (
    Action,
    Bliss,
    InMemorySearchIndex,
    InMemoryUnitOfWork,
    InvalidSnapshot,
    Memory,
    NodeType,
    Pain,
    PayloadSchema,
    SearchQuery,
    snapshot,
)
from far_memory_core.expiration import Background
from far_memory_core.storage import Transaction
from tests.host_support import restore_memory
from tests.test_search import OctetDistance


@pytest.mark.parametrize("operation", ["metadata", "neighbors", "search", "export"])
def test_read_pinned_before_expiration(clock, tick, config, monkeypatch, operation):
    entered, release = Event(), Event()

    def gate():
        entered.set()
        assert release.wait(5)

    def policy(meta, lower, upper):
        gate()
        return True

    with (
        Memory(config, clock.view, time_filter=policy) as memory,
        ThreadPoolExecutor(1) as pool,
    ):
        a, b = memory.write_batch([Pain(0, 0, 1), Bliss(0, 0, 1)])
        before = memory.get_metadata(a), memory.get_metadata(b)
        neighbors = memory.get_neighbors(a)
        query = SearchQuery(node_type=NodeType.PAIN, limit=1, time_from=0)
        if operation in ("metadata", "neighbors"):
            pin = memory._read

            def slow_pin():
                view = pin()
                gate()
                return view

            monkeypatch.setattr(memory, "_read", slow_pin)
        elif operation == "export":
            encode = snapshot.export

            def slow_export(*args):
                gate()
                return encode(*args)

            monkeypatch.setattr(snapshot, "export", slow_export)
        request = {
            "metadata": lambda: memory.get_metadata(a),
            "neighbors": lambda: memory.get_neighbors(a),
            "search": lambda: memory.search(query),
            "export": memory.export_snapshot,
        }[operation]
        future = pool.submit(request)
        try:
            assert entered.wait(5)
            tick.time = before[0].expires_at
            memory.collect_garbage()
            memory.drain_background()
        finally:
            release.set()
        result = future.result(5)
        if operation == "export":
            doc = json.loads(result)
            assert doc["clock"]["elapsed_ns"] == 0
            assert {n["id"] for n in doc["nodes"]} == {str(a), str(b)}
            assert len(doc["edges"]) == 1
        elif operation == "search":
            assert [r.node for r in result] == [before[0]]
        elif operation == "neighbors":
            assert result == neighbors
        else:
            assert result == before[0]
        assert memory.search(query) == []
        for read in (memory.get_metadata, memory.get_neighbors, memory.retrieve):
            with pytest.raises(KeyError):
                read(a)


@pytest.mark.parametrize("restart", [False, True])
def test_delayed_similarity_rechecks_liveness_and_generation(
    clock, tick, config, restart
):
    entered, release = Event(), Event()

    class SlowIndex(InMemorySearchIndex):
        def search(self, *args):
            hits = super().search(*args)
            entered.set()
            assert release.wait(5)
            return hits

    schema = PayloadSchema("octet", 1)
    key = NodeType.ACTION, schema
    with (
        Memory(
            config,
            clock.view,
            search_index=SlowIndex(),
            strategies={key: OctetDistance()},
        ) as memory,
        ThreadPoolExecutor(1) as pool,
    ):
        node = memory.write(Action(0, 0, schema, b"a", UUID(int=1)))
        memory.drain_background()
        query = SearchQuery(
            node_type=key[0], limit=1, payload_schema=schema, payload=b"a"
        )
        future = pool.submit(memory.search, query)
        try:
            assert entered.wait(5)
            if restart:
                doc = json.loads(memory.export_snapshot())
                doc["nodes"][0]["payload"] = "Yg=="
                memory.stop()
                clock.pause()
                memory.restore_snapshot(json.dumps(doc).encode())
                memory.start()
                memory.drain_background()
            else:
                tick.time = memory.get_metadata(node).expires_at
        finally:
            release.set()
        if restart:
            with pytest.raises(RuntimeError, match="restarted"):
                future.result(5)
            assert memory.search(replace(query, payload=b"b"))[0].similarity == 1
        else:
            assert future.result(5) == []


def test_offline_restore_joins_inflight_indexer_before_reusing_uuid(
    clock, config, monkeypatch
):
    encoding, finish, stopping, restore_requested = Event(), Event(), Event(), Event()
    order = []

    class Gated(OctetDistance):
        def encode(self, payload):
            if payload == b"a":
                encoding.set()
                assert finish.wait(5)
            return payload

    class Index(InMemorySearchIndex):
        def put(self, key, node, encoded):
            order.append(encoded)
            super().put(key, node, encoded)

    close = Background.close

    def close_and_signal(worker):
        stopping.set()
        close(worker)

    monkeypatch.setattr(Background, "close", close_and_signal)
    schema = PayloadSchema("octet", 1)
    key = NodeType.ACTION, schema
    memory = Memory(config, clock.view, strategies={key: Gated()}, search_index=Index())
    with memory, ThreadPoolExecutor(2) as pool:
        node = memory.write(Action(0, 0, schema, b"a", UUID(int=1)))
        try:
            assert encoding.wait(5)
            doc = json.loads(memory.export_snapshot())
            doc["nodes"][0]["payload"] = "Yg=="
            clock.pause()
            close_job = pool.submit(memory.stop)
            assert stopping.wait(5)

            def restore():
                restore_requested.set()
                memory.restore_snapshot(json.dumps(doc).encode())
                order.append("restored")

            restore_job = pool.submit(restore)
            assert restore_requested.wait(5)
        finally:
            finish.set()
        close_job.result(5)
        restore_job.result(5)
        memory.start()
        memory.drain_background()
        assert order == [b"a", "restored", b"b"]
        query = SearchQuery(
            node_type=key[0], limit=1, payload_schema=schema, payload=b"b"
        )
        assert [(hit.node.id, hit.similarity) for hit in memory.search(query)] == [
            (node, 1)
        ]


def test_snapshot_validation_preserves_entire_state(clock, config):
    memory = Memory(config, clock.view)
    with memory:
        node, _ = memory.write_batch(
            [Action(0, 0, PayloadSchema("cmd", 1), b"x", UUID(int=1)), Pain(1, 1, 0.5)]
        )
        data = memory.export_snapshot()
    clock.pause()
    for edit in (
        lambda d, a, p, e: d.update(version=1),
        lambda d, a, p, e: d.update(clock=float("nan")),
        lambda d, a, p, e: a.pop("payload"),
        lambda d, a, p, e: a.update(payload="??"),
        lambda d, a, p, e: a.update(type="Intention"),
        lambda d, a, p, e: p.update(intensity=float("inf")),
        lambda d, a, p, e: p.update(ended_at=0),
        lambda d, a, p, e: a.update(started_at=float("nan")),
        lambda d, a, p, e: a.update(created_at=3),
        lambda d, a, p, e: a.update(expires_at=float("inf")),
        lambda d, a, p, e: e.update(source=e["target"], target=e["source"]),
        lambda d, a, p, e: e.update(target=e["source"]),
        lambda d, a, p, e: e.update(type="Similarity"),
    ):
        doc = json.loads(data)
        a, p = sorted(doc["nodes"], key=lambda n: n["type"])
        edit(doc, a, p, doc["edges"][0])
        with pytest.raises(InvalidSnapshot):
            memory.restore_snapshot(json.dumps(doc).encode())
        assert (
            memory.export_snapshot() == data
            and memory.config == config
            and clock.now() == 0
        )
    with memory:
        assert memory.retrieve(node).experience.payload == b"x"


def test_huge_integer_ttl_preserves_batch_rollback(clock, config):
    from tests.test_writes import FailingStore

    store = FailingStore()
    with Memory(
        replace(config, initial_ttl_coefficient_ns=10**400),
        clock.view,
        unit_of_work=store,
    ) as memory:
        original = memory.write(Pain(0, 0, 0.25))
        before = memory.export_snapshot()
        store.fail_next = True
        with pytest.raises(OSError):
            memory.write_batch([Pain(0, 0, 1), Bliss(0, 0, 1)])
        assert (
            memory.export_snapshot() == before
            and memory.get_metadata(original).weight == 1.25
        )


def test_missing_last_zero_gap_transition_is_impossible_under_any_config(
    clock, tick, config
):
    memory = Memory(config, clock.view)
    with memory:
        memory.write(Pain(0, 1, 0.5))
        tick.time = 1
        memory.write(Bliss(1, 1, 0.5))
        before = memory.export_snapshot()
    clock.pause()
    doc = json.loads(before)
    assert len(doc["edges"]) == 1
    doc["edges"].clear()
    with pytest.raises(InvalidSnapshot):
        memory.restore_snapshot(json.dumps(doc).encode())
    assert memory.export_snapshot() == before


def test_just_outside_gap_and_late_touch_survive_restore(clock, tick, config):
    with Memory(config, clock.view) as memory:
        target = memory.write(Pain(2, 2, 0))
        tick.time = 1
        late = memory.write(Bliss(1, 2, 0))
        outside = memory.write(Pain(4, 4, 0))
        assert all(not memory.get_neighbors(n) for n in (target, late, outside))
        data = memory.export_snapshot()
    clock.pause()
    memory.restore_snapshot(data, config=replace(config, max_transition_gap_ns=1000))
    with memory:
        assert all(not memory.get_neighbors(n) for n in (target, late, outside))


def test_returned_collections_and_content_cannot_edit_the_store(clock, config):
    with Memory(config, clock.view) as memory:
        schema = PayloadSchema("octet", 1)
        node, affect = memory.write_batch(
            [Action(0, 0, schema, b"a", UUID(int=1)), Pain(0, 0, 1)]
        )
        full = memory.retrieve(node)
        state = memory.export_snapshot()
        neighbors = memory.get_neighbors(node)
        hits = memory.search(SearchQuery(node_type=NodeType.ACTION, limit=1))
        for obj, attr, value in (
            (full.experience, "payload", b"b"),
            (full.experience.payload_schema, "version", 2),
            (full.metadata, "expires_at", 0),
            (neighbors[0].node, "weight", 0),
            (hits[0].node, "started_at", 99),
            (memory.config, "base_weight", 3),
        ):
            with pytest.raises(FrozenInstanceError):
                setattr(obj, attr, value)
        assert not hasattr(neighbors[0].node, "intensity") and not hasattr(
            hits[0].node, "payload"
        )
        neighbors.clear()
        hits.clear()
        assert memory.get_neighbors(node)[0].node.id == affect
        assert memory.export_snapshot() == state


def test_legacy_transaction_rolls_back_clock_on_commit_failure(clock, tick, config):
    class LegacyStore(InMemoryUnitOfWork):
        fail = False

        @contextmanager
        def transaction(self, *, replace=False):
            with super().transaction(replace=replace) as tx:
                yield Transaction(tx.graph, tx.payloads)
                if self.fail:
                    self.fail = False
                    raise OSError("legacy publication failed")

    store = LegacyStore()
    memory = Memory(config, clock.view, unit_of_work=store)
    with memory:
        memory.write(Pain(0, 0, 1))
        first = memory.export_snapshot()
        tick.time = 3
        memory.write(Bliss(1, 1, 1))
        before = memory.export_snapshot()
    clock.pause()
    store.fail = True
    with pytest.raises(OSError):
        restore_memory(memory, clock, first)
    assert clock.now() == 3 and memory.export_snapshot() == before
    restore_memory(memory, clock, first)
    assert clock.now() == 0 and memory.export_snapshot() == first
