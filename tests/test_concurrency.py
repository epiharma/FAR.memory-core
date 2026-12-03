import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, Event

import pytest

from far_memory_core import InMemoryUnitOfWork, Memory, NodeType, Pain, SearchQuery


class GatedStore(InMemoryUnitOfWork):
    """Stop one chosen writer immediately before publication."""

    def __init__(self):
        super().__init__()
        self.gate = False
        self.staged = Event()
        self.release = Event()

    @contextmanager
    def transaction(self, *, replace=False):
        with super().transaction(replace=replace) as tx:
            yield tx
            if self.gate:
                self.gate = False
                self.staged.set()
                assert self.release.wait(5)


def test_no_lost_reinforcement(clock, config):
    with Memory(config, clock.view) as memory, ThreadPoolExecutor(8) as pool:
        node = memory.write(Pain(0, 0, 0.5))
        initial = memory.get_metadata(node)
        start = Barrier(8)

        def many():
            start.wait(5)
            return [memory.retrieve(node).metadata.expires_at for _ in range(20)]

        jobs = [pool.submit(many) for _ in range(8)]
        deadlines = sorted(t for job in jobs for t in job.result())
        assert deadlines == [initial.expires_at + 3 * i for i in range(1, 161)]
        assert memory.get_metadata(node).weight == initial.weight


@pytest.mark.parametrize("expire_first", [True, False])
def test_retrieval_expiration_race(clock, tick, config, expire_first):
    store = GatedStore()
    with (
        Memory(config, clock.view, unit_of_work=store) as memory,
        ThreadPoolExecutor(2) as pool,
    ):
        node = memory.write(Pain(0, 0, 1))
        tick.time = 20 if expire_first else 19
        store.gate = True
        first = pool.submit(
            memory.collect_garbage if expire_first else lambda: memory.retrieve(node)
        )
        try:
            assert store.staged.wait(5)
            tick.time = 20
            second = pool.submit(
                lambda: (
                    memory.retrieve(node) if expire_first else memory.collect_garbage()
                )
            )
        finally:
            store.release.set()
        first.result()
        if expire_first:
            with pytest.raises(KeyError):
                second.result()
        else:
            second.result()
            assert memory.get_metadata(node).expires_at == 24


def test_readers_pin_one_generation_and_can_run_together(clock, config):
    entered = Barrier(3)
    release = Event()

    def policy(meta, lower, upper):
        entered.wait(5)
        assert release.wait(5)
        return True

    with (
        Memory(config, clock.view, time_filter=policy) as memory,
        ThreadPoolExecutor(3) as pool,
    ):
        original = memory.write(Pain(0, 0, 1))
        before = memory.get_metadata(original)
        query = SearchQuery(node_type=NodeType.PAIN, limit=5, time_from=0)
        reads = [pool.submit(memory.search, query) for _ in range(2)]
        try:
            entered.wait(5)
            memory.write_batch([Pain(0, 0, 1), Pain(0, 0, 1)])
        finally:
            release.set()
        assert all([h.node for h in task.result()] == [before] for task in reads)
        assert memory.get_metadata(original).weight > before.weight


def test_online_export_during_batch_sees_whole_commit(clock, config):
    store = GatedStore()
    with (
        Memory(config, clock.view, unit_of_work=store) as memory,
        ThreadPoolExecutor(2) as pool,
    ):
        memory.write(Pain(0, 0, 1))
        store.gate = True
        write = pool.submit(memory.write_batch, [Pain(0, 0, 1), Pain(0, 0, 1)])
        try:
            assert store.staged.wait(5)
            assert len(store.read().graph.nodes()) == 1
            export = pool.submit(memory.export_snapshot)
        finally:
            store.release.set()
        write.result()
        doc = json.loads(export.result())
        assert len(doc["nodes"]) == len(doc["edges"]) == 3
