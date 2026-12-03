import json
from contextlib import contextmanager
from dataclasses import replace
from threading import Event
from uuid import UUID

import pytest

from far_memory_core import (
    Action,
    InMemoryUnitOfWork,
    Memory,
    NodeType,
    Pain,
    PayloadSchema,
    SearchQuery,
)
from far_memory_core.expiration import Background
from tests.test_search import OctetDistance


@pytest.mark.parametrize("operation", ["write", "retrieve"])
def test_partial_heap_update_rolls_back(clock, tick, config, monkeypatch, operation):
    store = InMemoryUnitOfWork()
    with Memory(config, clock.view, unit_of_work=store) as memory:
        original = memory.write(Pain(0, 0, 1))
        before = memory.export_snapshot()
        meta = memory.get_metadata(original)
        update = memory._deadlines.update
        staged = []

        def partial(entries):
            entries = list(entries)
            staged.extend(node for _, node in entries)
            update(entries[:1])
            raise OSError("heap update interrupted")

        with monkeypatch.context() as patch:
            patch.setattr(memory._deadlines, "update", partial)
            with pytest.raises(OSError, match="heap"):
                if operation == "write":
                    memory.write_batch([Pain(0, 0, 1), Pain(0, 0, 1)])
                else:
                    memory.retrieve(original)
        assert memory.export_snapshot() == before
        assert memory.get_metadata(original) == meta
        for node in set(staged) - {original}:
            with pytest.raises(KeyError):
                store.read().payloads.get(node)
        tick.time = meta.expires_at
        with pytest.raises(KeyError):
            memory.get_metadata(original)


def test_publication_guard_exit_failure_does_not_publish_replacement(
    clock, tick, config
):
    from tests.host_support import restore_memory

    class FallibleStore(InMemoryUnitOfWork):
        fail = False

        @contextmanager
        def transaction(self, *, replace=False):
            with super().transaction(replace=replace) as tx:
                yield tx
                if self.fail:

                    @contextmanager
                    def failure():
                        yield
                        raise OSError("publication failed")

                    tx.guard_publication(failure())

    store = FallibleStore()
    memory = Memory(config, clock.view, unit_of_work=store)
    with memory:
        first = memory.write(Pain(0, 0, 1))
        earlier = memory.export_snapshot()
        tick.time = 3
        second = memory.write(Pain(1, 1, 1))
        before = memory.export_snapshot()
        metadata = [memory.get_metadata(n) for n in (first, second)]
    clock.pause()
    store.fail = True
    with pytest.raises(OSError, match="publication"):
        restore_memory(memory, clock, earlier, config=replace(config, base_weight=3))
    assert clock.now() == 3 and memory.config == config
    assert memory.export_snapshot() == before
    store.fail = False
    with memory:
        assert [memory.get_metadata(n) for n in (first, second)] == metadata


def test_cleanup_submission_failure_is_retryable(clock, tick, config, monkeypatch):
    store = InMemoryUnitOfWork()
    with Memory(config, clock.view, unit_of_work=store) as memory:
        node = memory.write(Pain(0, 0, 1))
        memory.drain_background()
        tick.time = 20

        def unavailable(self, job):
            raise OSError("queue unavailable")

        with monkeypatch.context() as patch:
            patch.setattr(Background, "submit", unavailable)
            with pytest.raises(KeyError):
                memory.get_metadata(node)
        assert store.read().payloads.get(node).intensity == 1
        memory.collect_garbage()
        memory.drain_background()
        with pytest.raises(KeyError):
            store.read().payloads.get(node)


def test_initial_index_submission_failure_can_retry(clock, config, monkeypatch):
    schema = PayloadSchema("octet", 1)
    key = NodeType.ACTION, schema
    memory = Memory(config, clock.view, strategies={key: OctetDistance()})
    try:

        def unavailable(self, job):
            raise OSError("reset queue unavailable")

        with monkeypatch.context() as patch:
            patch.setattr(Background, "submit", unavailable)
            memory.start()
        node = memory.write(Action(0, 0, schema, b"x", UUID(int=1)))
        meta = memory.get_metadata(node)
        memory.retry_indexing()
        memory.drain_background()
        query = SearchQuery(
            node_type=key[0], limit=1, payload=b"x", payload_schema=schema
        )
        assert [hit.node for hit in memory.search(query)] == [meta]
    finally:
        memory.stop()


def test_failed_shutdown_cannot_release_old_index_work_into_restored_ids(
    clock, config, monkeypatch
):
    entered, release = Event(), Event()
    schema = PayloadSchema("octet", 1)
    key = NodeType.ACTION, schema

    class Gated(OctetDistance):
        def encode(self, payload):
            if payload == b"a":
                entered.set()
                assert release.wait(5)
            return payload

    memory = Memory(config, clock.view, strategies={key: Gated()})
    memory.start()
    try:
        node = memory.write(Action(0, 0, schema, b"a", UUID(int=1)))
        assert entered.wait(5)
        doc = json.loads(memory.export_snapshot())
        doc["nodes"][0]["payload"] = "Yg=="  # same UUID, payload b"b"
        replacement = json.dumps(doc).encode()
        clock.pause()
        with monkeypatch.context() as patch:

            def interrupted(self):
                raise OSError("join interrupted")

            patch.setattr(Background, "close", interrupted)
            with pytest.raises(OSError, match="join interrupted"):
                memory.stop()
        with pytest.raises(RuntimeError):
            memory.restore_snapshot(replacement)
        with pytest.raises(RuntimeError):
            memory.start()
    finally:
        release.set()
        memory.stop()
    memory.restore_snapshot(replacement)
    with memory:
        memory.drain_background()
        query = SearchQuery(
            node_type=key[0], limit=1, payload=b"b", payload_schema=schema
        )
        assert [(hit.node.id, hit.similarity) for hit in memory.search(query)] == [
            (node, 1)
        ]


def test_invalid_clock_sample_cannot_forget_live_graph(
    config, clock, tick, monkeypatch
):
    with Memory(config, clock.view) as memory:
        node = memory.write(Pain(0, 0, 1))
        before = memory.export_snapshot()
        for sample in (float("inf"), float("nan")):
            with monkeypatch.context() as patch:
                patch.setattr(tick, "now_ns", lambda: sample)
                with pytest.raises(TypeError):
                    memory.get_metadata(node)
            assert memory.export_snapshot() == before


def test_zero_credit_does_not_accumulate_duplicate_deadlines(config, clock):
    config = replace(
        config, retrieval_ttl_coefficient_ns=0, propagation_ttl_coefficient_ns=0
    )
    with Memory(config, clock.view) as memory:
        first = memory.write(Pain(0, 0, 1))
        second = memory.write(Pain(0, 0, 1))
        initial = memory.get_metadata(first)
        for _ in range(50):
            assert memory.retrieve(first).metadata == initial
        assert sorted(memory._deadlines._heap) == sorted(
            (memory.get_metadata(n).expires_at, n) for n in (first, second)
        )
