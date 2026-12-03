"""Exact duration arithmetic with one ceiling per recipient and operation."""

from collections import defaultdict
from collections.abc import Collection
from dataclasses import replace
from fractions import Fraction
from uuid import UUID

from far_contracts import AgentDuration, AgentTimestamp

from .config import MemoryConfig
from .domain import integer
from .storage import GraphRepository
from .weight import distances


def _quantize(value: Fraction) -> AgentDuration:
    return AgentDuration(-(-value.numerator // value.denominator))


def set_deadline(graph: GraphRepository, node: UUID, deadline: AgentTimestamp) -> None:
    integer(deadline, "expires_at", 0)
    row = graph.get(node)
    graph.put(replace(row, metadata=replace(row.metadata, expires_at=deadline)))


def _extend(graph: GraphRepository, node: UUID, delta: Fraction) -> None:
    duration = _quantize(delta)
    if duration:
        previous = graph.get(node).metadata.expires_at
        set_deadline(graph, node, AgentTimestamp(previous + duration))


def initialize_batch(
    graph: GraphRepository,
    new: Collection[UUID],
    now: AgentTimestamp,
    config: MemoryConfig,
) -> set[UUID]:
    new_ids = set(new)
    credits: dict[UUID, Fraction] = defaultdict(Fraction)
    for node in new_ids:
        row = graph.get(node)
        duration = _quantize(
            config.initial_ttl_coefficient_ns * Fraction(row.metadata.weight)
        )
        set_deadline(graph, node, AgentTimestamp(now + duration))
        if not row.intensity or not config.propagation_ttl_coefficient_ns:
            continue
        for neighbor, hops in distances(
            graph, [node], config.max_propagation_depth
        ).items():
            if neighbor not in new_ids:
                credits[neighbor] += (
                    config.propagation_ttl_coefficient_ns
                    * Fraction(row.intensity)
                    * Fraction(config.affective_decay_factor) ** hops
                )
    for node, credit in credits.items():
        _extend(graph, node, credit)
    return new_ids.union(credits)


def reinforce(graph: GraphRepository, node: UUID, config: MemoryConfig) -> None:
    meta = graph.get(node).metadata
    _extend(graph, node, config.retrieval_ttl_coefficient_ns * Fraction(meta.weight))
