"""One public history, run against archived seconds code and migrated ns code."""

import json
import sys
from fractions import Fraction
from uuid import UUID

from far_memory_core import (
    Action,
    Bliss,
    Memory,
    MemoryConfig,
    NodeType,
    Pain,
    PayloadSchema,
    SearchQuery,
    SensorySnapshot,
)


def run(mode):
    ns = mode == "ns"
    scale = 10**9 if ns else 1
    if ns:
        from far_clock import AgentClock, ManualTimeSource

        source = ManualTimeSource()
        clock = AgentClock(source)
        clock.start()
        port = clock.view
    else:
        from far_memory_core import AgentClock

        physical = [0]
        clock = AgentClock(lambda: physical[0])
        clock.resume()
        port = clock
    keys = [
        "initial_ttl_coefficient",
        "retrieval_ttl_coefficient",
        "propagation_ttl_coefficient",
        "max_transition_gap",
    ]
    config = MemoryConfig(
        **{
            k + ("_ns" if ns else ""): v * scale
            for k, v in zip(keys, (10, 2, 4, 1), strict=True)
        },
        gc_interval_seconds=1000,
    )
    memory = Memory(config, port)
    identities = {}
    observations = []

    def advance(seconds):
        if ns:
            source.advance(seconds * scale)
        else:
            physical[0] += seconds

    def capture():
        # Compare actual public results, normalizing units/UUIDs only.
        results = []
        edges = set()
        for kind in NodeType:
            for hit in memory.search(SearchQuery(node_type=kind, limit=100)):
                m = hit.node
                times = [
                    str(Fraction(getattr(m, k)) / scale)
                    for k in ("started_at", "ended_at", "created_at", "expires_at")
                ]
                results.append([identities[m.id], kind.value, times, m.weight])
                for neighbor in memory.get_neighbors(m.id):
                    a, b = identities[m.id], identities[neighbor.node.id]
                    if neighbor.edge_type.value == "CoTemporal":
                        a, b = sorted((a, b))
                    elif neighbor.direction.value == "Incoming":
                        a, b = b, a
                    edges.add((a, b, neighbor.edge_type.value))
        observations.append({"nodes": sorted(results), "edges": sorted(edges)})

    device = UUID(int=1)
    schema = PayloadSchema("bytes", 1)
    with memory:
        items = [
            Action(0, scale, schema, b"a", device),
            SensorySnapshot(scale, 2 * scale, schema, b"b", device),
        ]
        for label, node in zip(
            ("action", "sensor"), memory.write_batch(items), strict=True
        ):
            identities[node] = label
        capture()
        advance(2)
        ids = memory.write_batch(
            [Pain(2 * scale, 2 * scale, 0.5), Bliss(2 * scale, 3 * scale, 0.25)]
        )
        for label, node in zip(("pain", "bliss"), ids, strict=True):
            identities[node] = label
        memory.retrieve(next(n for n, v in identities.items() if v == "action"))
        capture()
        identities[memory.write(Action(scale, 2 * scale, schema, b"late", device))] = (
            "late"
        )
        capture()
        saved = memory.export_snapshot()
    clock.pause()
    memory.restore_snapshot(saved)  # Clock is already at this exact checkpoint.
    assert memory.export_snapshot() == saved
    if ns:
        clock.start()
    else:
        clock.resume()
    with memory:
        capture()
        advance(11)
        capture()
        advance(100)
        capture()
    return observations


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]), sort_keys=True))
