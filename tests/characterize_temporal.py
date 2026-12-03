"""Direct reference-adapter temporal scan, independently runnable on old/new code."""

import json
import statistics
import sys
from time import perf_counter_ns
from uuid import UUID

from far_memory_core import InMemoryUnitOfWork, Pain, Record


def run(mode):
    size = 1536
    store = InMemoryUnitOfWork()
    with store.transaction() as tx:
        for i in range(size):
            timestamp = i * 10**9 if mode == "ns" else float(i)
            tx.graph.put(Record.new(UUID(int=i + 1), Pain(timestamp, timestamp, 0), 0))
    graph = store.read().graph
    samples = []
    for i in range(200):
        index = (i * 17) % size
        point = index * 10**9 if mode == "ns" else float(index)
        gap = 10**9 if mode == "ns" else 1.0
        start = perf_counter_ns()
        candidates = graph.temporal_candidates(point, point, gap)
        samples.append((perf_counter_ns() - start) / 1000)
        assert len(candidates) == (1 if index == 0 else 2)
    return {
        "mode": mode,
        "nodes": size,
        "queries": 200,
        "median_us": statistics.median(samples),
    }


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1])))
