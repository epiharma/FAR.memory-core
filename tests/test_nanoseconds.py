from dataclasses import replace
from fractions import Fraction
from itertools import permutations
from math import ceil

import pytest
from far_clock import AgentClock, ManualTimeSource
from far_contracts import AgentTimestamp

from far_memory_core import (
    Bliss,
    Memory,
    NodeType,
    Pain,
    SearchQuery,
    started_in_window,
)


@pytest.mark.parametrize("value", [True, False, -1, 1.0, None, "1"])
def test_invalid_temporal_inputs(value, config):
    with pytest.raises(ValueError):
        Pain(value, 1, 0)
    if value is not None:  # None remains the supported absent-bound sentinel.
        with pytest.raises(ValueError):
            SearchQuery(node_type=NodeType.PAIN, limit=1, time_from=value)
    for field in (
        "initial_ttl_coefficient_ns",
        "retrieval_ttl_coefficient_ns",
        "propagation_ttl_coefficient_ns",
        "max_transition_gap_ns",
    ):
        with pytest.raises(ValueError):
            replace(config, **{field: value})


@pytest.mark.parametrize("weight", [0.25, 1.0, 1.25, 1.5, 2**-1074, 1e308])
@pytest.mark.parametrize("coefficient", [1, 10**400])
def test_exact_initial_and_retrieval_quantization(clock, config, weight, coefficient):
    cfg = replace(
        config,
        base_weight=weight,
        initial_ttl_coefficient_ns=coefficient,
        retrieval_ttl_coefficient_ns=coefficient,
    )
    with Memory(cfg, clock.view) as memory:
        node = memory.write(Pain(0, 0, 0))
        expected = ceil(Fraction(coefficient) * Fraction(weight))
        assert memory.get_metadata(node).weight == weight
        assert memory.get_metadata(node).expires_at == expected > 0
        for credit in range(1, 4):
            assert memory.retrieve(node).metadata.expires_at == (credit + 1) * expected


def test_aggregate_before_ceiling_is_order_independent(config):
    cfg = replace(
        config, initial_ttl_coefficient_ns=100, propagation_ttl_coefficient_ns=1
    )
    for order in permutations([Pain(0, 0, 1), Bliss(0, 0, 1)]):
        owner = AgentClock(ManualTimeSource())
        owner.start()
        with Memory(cfg, owner.view) as memory:
            target = memory.write(Pain(0, 0, 0))
            before = memory.get_metadata(target)
            memory.write_batch(order)
            # Two 0.5 ns contributions grant 1 ns in total, never 2 ns.
            assert memory.get_metadata(target).expires_at == before.expires_at + 1


def test_tiny_propagation_does_not_underflow_and_zero_stays_zero(clock, config):
    cfg = replace(
        config, propagation_ttl_coefficient_ns=1, retrieval_ttl_coefficient_ns=0
    )
    with Memory(cfg, clock.view) as memory:
        target = memory.write(Pain(0, 0, 0))
        before = memory.get_metadata(target).expires_at
        memory.write(Bliss(0, 0, 2**-1074))
        assert memory.get_metadata(target).expires_at == before + 1
        heap = list(memory._deadlines._heap)
        for _ in range(10):
            memory.retrieve(target)
        assert memory._deadlines._heap == heap


def test_exact_ns_boundaries_and_huge_absolute_time(clock, tick, config):
    from far_clock import ClockSnapshot

    origin = 10**1000
    clock.pause()
    clock.restore(ClockSnapshot(1, clock.timeline_id, AgentTimestamp(origin)))
    clock.start()
    cfg = replace(
        config,
        initial_ttl_coefficient_ns=10,
        retrieval_ttl_coefficient_ns=1,
        max_transition_gap_ns=1,
    )
    with Memory(cfg, clock.view, time_filter=started_in_window) as memory:
        a, b, point = memory.write_batch(
            [
                Pain(origin, origin + 1, 0),
                Bliss(origin + 1, origin + 2, 0),
                Pain(origin + 1, origin + 1, 0),
            ]
        )
        assert memory.get_metadata(a).created_at == origin
        edges = {(n.node.id, n.edge_type.value) for n in memory.get_neighbors(a)}
        assert edges == {(b, "Transition"), (point, "Transition")}
        assert {
            (n.node.id, n.edge_type.value) for n in memory.get_neighbors(point)
        } == {(a, "Transition"), (b, "CoTemporal")}
        assert [
            x.node.id
            for x in memory.search(
                SearchQuery(
                    node_type=NodeType.BLISS,
                    time_from=origin + 1,
                    time_to=origin + 2,
                    limit=10,
                )
            )
        ] == [b]
        tick.advance(9)
        assert memory.retrieve(a).metadata.expires_at == origin + 11
        tick.advance(1)
        with pytest.raises(KeyError):
            memory.retrieve(b)
        assert memory.get_metadata(a).expires_at == origin + 11
        tick.advance(1)
        with pytest.raises(KeyError):
            memory.retrieve(a)


def test_gap_equal_and_one_ns_outside_and_late_arrival(clock, config):
    with Memory(replace(config, max_transition_gap_ns=1), clock.view) as memory:
        early = memory.write(Pain(0, 1, 0))
        equal = memory.write(Pain(2, 2, 0))
        outside = memory.write(Pain(4, 4, 0))
        assert [n.node.id for n in memory.get_neighbors(equal)] == [early]
        assert not memory.get_neighbors(outside)
        late = memory.write(Bliss(1, 1, 0))
        assert [n.node.id for n in memory.get_neighbors(late)] == [early]
        assert not memory.get_neighbors(outside)
