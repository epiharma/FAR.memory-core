"""Time the reference backend. Run one size in a fresh process for each trial."""

import argparse
import ctypes
import gc
import json
import logging
import os
import tomllib
import weakref
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from pathlib import Path
from random import Random
from threading import Barrier
from time import perf_counter_ns
from uuid import UUID

from far_clock import AgentClock, ManualTimeSource
from far_contracts import AgentTimestamp

from far_memory_core import (
    Action,
    Bliss,
    Experience,
    InMemorySearchIndex,
    InMemoryUnitOfWork,
    Memory,
    MemoryConfig,
    NodeType,
    Pain,
    PayloadSchema,
    SearchQuery,
    SensorySnapshot,
    SimilarityStrategy,
)
from far_memory_core.search import StrategyKey


def milliseconds(start: int) -> float:
    return (perf_counter_ns() - start) / 1e6


def quantiles(samples: list[float]) -> list[float]:
    ordered = sorted(samples)
    return [round(ordered[ceil(q * len(ordered)) - 1], 4) for q in (0.50, 0.95, 0.99)]


def peak_working_set_mib() -> float | None:
    if os.name != "nt":
        return None
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            *[
                (name, ctypes.c_size_t)
                for name in (
                    "PeakWorkingSetSize",
                    "WorkingSetSize",
                    "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage",
                    "PagefileUsage",
                    "PeakPagefileUsage",
                )
            ],
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    handle = wintypes.HANDLE(-1)  # GetCurrentProcess pseudo-handle.
    if not ctypes.windll.psapi.GetProcessMemoryInfo(
        handle, ctypes.byref(counters), counters.cb
    ):
        raise ctypes.WinError()
    return round(int(counters.PeakWorkingSetSize) / 2**20, 2)


class Octets:
    def encode(self, payload: bytes) -> bytes:
        return payload

    def similarity(self, sample: bytes, candidate: bytes) -> float:
        return 1 - abs(sample[0] - candidate[0]) / 255


class MeasuredIndex(InMemorySearchIndex):
    broken = False

    def put(self, key: StrategyKey, node: UUID, encoded: bytes) -> None:
        if self.broken:
            raise OSError("synthetic index outage")
        super().put(key, node, encoded)

    def count(self) -> int:
        with self._lock:
            return len(self._entries)


def run(size: int, path: Path) -> dict[str, int | float | list[float] | None]:
    with path.open("rb") as stream:
        load: dict[str, int] = tomllib.load(stream)["workload"]
    config = MemoryConfig.from_toml(path)
    rng = Random(load["seed"])
    schema, device = PayloadSchema("octets", 1), UUID(int=1)
    items: list[Experience] = []
    for i in range(size):
        if i >= size // 3 and i % load["affect_every"] == 0:
            kind = (Pain, Bliss)[(i // load["affect_every"]) % 2]
            items.append(
                kind(
                    AgentTimestamp((i) * 1_000_000_000),
                    AgentTimestamp((i) * 1_000_000_000),
                    0.75,
                )
            )
        else:
            fragment = SensorySnapshot if i < size // 3 or i % 2 else Action
            items.append(
                fragment(
                    AgentTimestamp((i) * 1_000_000_000),
                    AgentTimestamp((i) * 1_000_000_000),
                    schema,
                    rng.randbytes(load["payload_bytes"]),
                    device,
                )
            )
    tick = ManualTimeSource()
    clock = AgentClock(tick)
    clock.start()
    index = MeasuredIndex()
    store = InMemoryUnitOfWork()
    strategies: dict[StrategyKey, SimilarityStrategy] = {
        (t, schema): Octets() for t in (NodeType.SENSORY, NodeType.ACTION)
    }
    memory = Memory(
        config,
        clock.view,
        unit_of_work=store,
        strategies=strategies,
        search_index=index,
    )
    ids: list[UUID] = []
    stats: dict[str, int | float | list[float] | None] = {"nodes": size}
    total = perf_counter_ns()
    with memory:
        for label, inputs, batch_size in (
            ("sensory", items[: size // 3], 1),
            ("mixed", items[size // 3 : 2 * size // 3], 1),
            ("batch", items[2 * size // 3 :], load["batch_size"]),
        ):
            samples = []
            phase = perf_counter_ns()
            for start in range(0, len(inputs), batch_size):
                group = inputs[start : start + batch_size]
                t = perf_counter_ns()
                if batch_size == 1:
                    ids.append(memory.write(group[0]))
                else:
                    ids.extend(memory.write_batch(group))
                samples.append(milliseconds(t))
            stats[label + "_nodes_s"] = round(
                len(inputs) * 1000 / milliseconds(phase), 1
            )
            stats[label + "_ms"] = quantiles(samples)
            eligible = sum(
                isinstance(x, (Action, SensorySnapshot)) for x in items[: len(ids)]
            )
            stats[label + "_pending_index"] = eligible - index.count()

        t = perf_counter_ns()
        memory.drain_background()
        stats["index_drain_ms"] = milliseconds(t)
        expected = sum(isinstance(x, (Action, SensorySnapshot)) for x in items)
        assert index.count() == expected

        barrier = Barrier(load["reader_threads"])

        def reader(targets: list[UUID]) -> list[float]:
            barrier.wait()
            samples = []
            for node in targets:
                t = perf_counter_ns()
                memory.retrieve(node)
                samples.append(milliseconds(t))
            return samples

        with ThreadPoolExecutor(load["reader_threads"]) as pool:
            jobs = [
                pool.submit(reader, rng.choices(ids, k=load["reads_per_thread"]))
                for _ in range(load["reader_threads"])
            ]
            stats["retrieve_ms"] = quantiles([t for job in jobs for t in job.result()])
        stats["heap"] = len(memory._deadlines._heap)
        query = SearchQuery(
            node_type=NodeType.SENSORY,
            limit=load["search_limit"],
            payload_schema=schema,
            payload=b"x",
        )
        samples = []
        for _ in range(load["searches"]):
            t = perf_counter_ns()
            assert memory.search(query)
            samples.append(milliseconds(t))
        stats["search_ms"] = quantiles(samples)
        t = perf_counter_ns()
        data = memory.export_snapshot()
        stats["export_ms"] = milliseconds(t)
        stats["edges"] = len(json.loads(data)["edges"])
        stats["snapshot_bytes"] = len(data)

        index.broken = True
        memory.rebuild_index()
        memory.drain_background()
        stats["failed_ids"] = len(memory._indexing.failed())
        assert stats["failed_ids"] == expected
        index.broken = False
        t = perf_counter_ns()
        memory.retry_indexing()
        memory.drain_background()
        stats["index_retry_ms"] = milliseconds(t)
        assert not memory._indexing.failed() and index.count() == expected
    clock.pause()
    t = perf_counter_ns()
    memory.restore_snapshot(data)
    stats["restore_ms"] = milliseconds(t)
    clock.start()
    with memory:
        memory.drain_background()
        assert memory.export_snapshot() == data
        pinned = store.read()
        old_reader = weakref.ref(pinned.graph)
        deadline = max(pinned.graph.get(n).metadata.expires_at for n in ids)
        # A controlled time source makes every row due in one collection.
        tick.advance(deadline - tick.now_ns())
        with memory._writer:
            t = perf_counter_ns()
            memory.collect_garbage()
            stats["expire_ms"] = milliseconds(t)
            stats["cleanup_pending"] = len(memory._garbage)
        memory.drain_background()
        assert (
            not store.read().graph.nodes() and not memory._garbage and not index.count()
        )
        assert not memory._deadlines._heap
        retained = (pinned.payloads.get(n) for n in ids)
        stats["pinned_payload_bytes"] = sum(
            len(item.payload)
            for item in retained
            if isinstance(item, (Action, SensorySnapshot))
        )
        del pinned
        gc.collect()
        assert old_reader() is None
    stats["duration_ms"] = milliseconds(total)
    stats["peak_working_set_mib"] = peak_working_set_mib()
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, required=True)
    parser.add_argument(
        "--config", type=Path, default=Path(__file__).with_suffix(".toml")
    )
    args = parser.parse_args()
    if args.size < 3:
        parser.error("--size must be at least 3")
    # Failures in the induced outage are counted above. Keep stdout machine-readable.
    logging.getLogger("far_memory_core.indexing").setLevel(logging.CRITICAL)
    print(json.dumps(run(args.size, args.config), sort_keys=True))
