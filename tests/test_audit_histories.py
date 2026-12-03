import json
from dataclasses import replace
from math import ceil, inf
from random import Random
from uuid import UUID

import pytest

from far_memory_core import (
    Action,
    Bliss,
    EdgeType,
    Memory,
    NodeType,
    Pain,
    PayloadSchema,
    SearchQuery,
    SensorySnapshot,
)


def action(t):
    return Action(t, t, PayloadSchema("cmd", 1), b"x", UUID(int=1))


def test_new_affect_shortens_path_to_old_affect_but_only_credits_itself(clock, config):
    with Memory(config, clock.view) as memory:
        target, *_, old = memory.write_batch(
            [action(t) for t in range(4)] + [Pain(4, 4, 1)]
        )
        before = memory.get_metadata(target)
        assert before.weight == 1 + 0.5**4
        fresh = memory.write(Bliss(0, 5, 0.5))
        after = memory.get_metadata(target)
        assert after == replace(
            before,
            weight=1 + 0.5**2 + 0.5 * 0.5,
            expires_at=before.expires_at + 1,
        )
        assert memory.get_metadata(old).weight == 2 + 0.5 * 0.5
        assert memory.get_metadata(fresh).expires_at == 10 * (1 + 0.5 + 0.5)
        assert memory.retrieve(target).metadata.expires_at == after.expires_at + ceil(
            2 * after.weight
        )


def test_losing_shortcut_increases_finite_distance_without_revoking_ttl(
    clock, tick, config
):
    with Memory(config, clock.view) as memory:
        path = memory.write_batch([action(t) for t in range(4)] + [Pain(4, 4, 1)])
        for node in path:
            for _ in range(3):
                memory.retrieve(node)
        before = [memory.get_metadata(n) for n in path]
        bridge = memory.write(replace(action(0), ended_at=5))
        assert memory.get_metadata(path[0]) == replace(before[0], weight=1.25)
        tick.time = memory.get_metadata(bridge).expires_at
        assert [memory.get_metadata(n) for n in path] == before
        assert before[0].weight == 1 + 0.5**4
        assert {n.node.id for n in memory.get_neighbors(path[0])} == {path[1]}


class Model:
    """Discrete test times permit a set-of-instants oracle for half-open intervals."""

    def __init__(self, config):
        self.cfg = config
        self.items = {}
        self.edges = set()
        self.deadlines = {}

    def expire(self, now):
        due = {n for n, deadline in self.deadlines.items() if deadline <= now}
        for n in due:
            del self.deadlines[n], self.items[n]
        self.edges = {
            (a, b, t) for a, b, t in self.edges if a not in due and b not in due
        }

    def distances(self):
        nodes = list(self.items)
        d = {(a, b): 0 if a == b else inf for a in nodes for b in nodes}
        for a, b, _ in self.edges:
            d[a, b] = d[b, a] = 1
        for k in nodes:
            for a in nodes:
                for b in nodes:
                    d[a, b] = min(d[a, b], d[a, k] + d[k, b])
        return d

    def contribution(self, a, b, distances):
        item = self.items[b]
        hops = distances[a, b]
        if isinstance(item, (Pain, Bliss)) and hops <= self.cfg.max_propagation_depth:
            return item.intensity * self.cfg.affective_decay_factor**hops
        return 0

    def weight(self, node, distances):
        return self.cfg.base_weight + sum(
            self.contribution(node, b, distances) for b in self.items
        )

    def add(self, batch, now):
        old = list(self.items)
        self.items.update(batch)
        instants = {
            n: set(range(x.started_at, x.ended_at)) or {x.started_at}
            for n, x in self.items.items()
        }
        for n, item in batch.items():
            earlier = []
            for other, x in self.items.items():
                if other == n:
                    continue
                if instants[n] & instants[other]:
                    a, b = sorted((n, other))
                    self.edges.add((a, b, EdgeType.COTEMPORAL))
                elif (
                    0 <= item.started_at - x.ended_at <= self.cfg.max_transition_gap_ns
                ):
                    earlier.append((x.ended_at, other))
            if earlier:
                latest = max(t for t, _ in earlier)
                self.edges.update(
                    (p, n, EdgeType.TRANSITION) for t, p in earlier if t == latest
                )
        d = self.distances()
        for n in batch:
            self.deadlines[n] = now + ceil(
                self.cfg.initial_ttl_coefficient_ns * self.weight(n, d)
            )
        for n in old:
            self.deadlines[n] += ceil(
                self.cfg.propagation_ttl_coefficient_ns
                * sum(self.contribution(n, b, d) for b in batch)
            )

    def check(self, memory):
        data = json.loads(memory.export_snapshot())
        assert {
            (UUID(e["source"]), UUID(e["target"]), EdgeType(e["type"]))
            for e in data["edges"]
        } == self.edges
        assert len(data["edges"]) == len(self.edges)
        d = self.distances()
        live = {
            h.node.id: h.node
            for kind in NodeType
            for h in memory.search(
                SearchQuery(node_type=kind, limit=len(self.items) + 1)
            )
        }
        assert live.keys() == self.items.keys()
        for n, meta in live.items():
            assert meta.weight == self.weight(n, d)
            assert meta.expires_at == self.deadlines[n]


@pytest.mark.parametrize("seed", [14713, 93039])
def test_operation_history_against_independent_topology_and_deadline_model(
    config, clock, tick, seed
):
    rng = Random(seed)
    cfg = replace(config, max_propagation_depth=3, initial_ttl_coefficient_ns=6)
    model = Model(cfg)
    memory = Memory(cfg, clock.view)
    with memory:
        for step in range(60):
            tick.time += rng.randrange(4)
            model.expire(tick.time)
            if step % 9 == 8:
                data = memory.export_snapshot()
                memory.stop()
                clock.pause()
                memory.restore_snapshot(data)
                clock.start()
                memory.start()
                assert memory.export_snapshot() == data
            elif step % 4 == 3 and model.items:
                n = rng.choice(list(model.items))
                model.deadlines[n] += ceil(
                    cfg.retrieval_ttl_coefficient_ns
                    * model.weight(n, model.distances())
                )
                full = memory.retrieve(n)
                assert full.experience == model.items[n]
            else:
                batch = []
                for _ in range(rng.randrange(1, 5)):
                    t = rng.randrange(10)
                    end = t + rng.randrange(4)
                    cls = rng.choice([Action, SensorySnapshot, Pain, Bliss])
                    if cls in (Action, SensorySnapshot):
                        item = cls(
                            t, end, PayloadSchema("byte", 1), bytes([step]), UUID(int=1)
                        )
                    else:
                        item = cls(t, end, rng.randrange(5) / 4)
                    batch.append(item)
                model.add(
                    dict(zip(memory.write_batch(batch), batch, strict=True)), tick.time
                )
            model.check(memory)
