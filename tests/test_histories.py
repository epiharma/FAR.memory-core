from itertools import combinations
from math import inf
from random import Random
from uuid import UUID

import pytest

from far_memory_core import (
    Action,
    AgentClock,
    Bliss,
    Direction,
    EdgeType,
    Memory,
    NodeType,
    Pain,
    PayloadSchema,
    SearchQuery,
    SensorySnapshot,
)


def test_generated_live_histories_match_independent_reference(config, clock, tick):
    rng = Random(54153)
    schema = PayloadSchema("octet", 1)
    device = UUID(int=1)
    original = {}
    with Memory(config, clock) as memory:
        for _ in range(45):
            tick.time += rng.randrange(4)
            items = []
            for _ in range(rng.randrange(1, 4)):
                start = rng.randrange(20)
                end = start + rng.randrange(4)
                cls = rng.choice([Action, SensorySnapshot, Pain, Bliss])
                if cls in (Action, SensorySnapshot):
                    items.append(cls(start, end, schema, b"x", device))
                else:
                    items.append(cls(start, end, rng.choice([0, 0.25, 0.5, 1])))
            original.update(zip(memory.write_batch(items), items, strict=True))
            live = {
                h.node.id: h.node
                for kind in NodeType
                for h in memory.search(SearchQuery(node_type=kind, limit=len(original)))
            }
            distances = {(i, j): 0 if i == j else inf for i in live for j in live}
            for node in live:
                connections = memory.get_neighbors(node)
                assert len({n.node.id for n in connections}) == len(connections)
                for neighbor in connections:
                    other = neighbor.node.id
                    assert other != node and neighbor.node == live[other]
                    distances[node, other] = 1
                    if (
                        neighbor.edge_type is EdgeType.TRANSITION
                        and neighbor.direction is Direction.OUTGOING
                    ):
                        assert live[node].ended_at <= live[other].started_at
            for i, j in combinations(live, 2):
                assert distances[i, j] == distances[j, i]
            for k in live:
                for i in live:
                    for j in live:
                        distances[i, j] = min(
                            distances[i, j], distances[i, k] + distances[k, j]
                        )
            for i, meta in live.items():
                weight = config.base_weight
                for j in live:
                    if (
                        isinstance(original[j], (Pain, Bliss))
                        and distances[i, j] <= config.max_propagation_depth
                    ):
                        weight += (
                            original[j].intensity
                            * config.affective_decay_factor ** distances[i, j]
                        )
                assert meta.weight == pytest.approx(weight)
                assert tick.time < meta.expires_at
            data = memory.export_snapshot()
            offline = Memory(config, AgentClock())
            offline.restore_snapshot(data)
            assert offline.export_snapshot() == data
