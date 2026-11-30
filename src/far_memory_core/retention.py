from collections import defaultdict
from collections.abc import Collection
from dataclasses import replace
from math import fsum
from uuid import UUID

from .config import MemoryConfig
from .domain import number
from .storage import GraphRepository
from .weight import distances


def set_deadline(graph: GraphRepository, node: UUID, deadline: float) -> None:
    number(deadline, "expires_at")
    row = graph.get(node)
    graph.put(replace(row, metadata=replace(row.metadata, expires_at=deadline)))


def _extend(graph: GraphRepository, node: UUID, deltas: Collection[float]) -> None:
    previous = graph.get(node).metadata.expires_at
    deadline = fsum([previous, *deltas])
    if deadline == previous and any(deltas):
        raise ValueError("TTL extension is below deadline precision")
    set_deadline(graph, node, deadline)


def initialize_batch(
    graph: GraphRepository, new: Collection[UUID], now: float, config: MemoryConfig
) -> set[UUID]:
    new_ids = set(new)
    credits: dict[UUID, list[float]] = defaultdict(list)
    for node in new_ids:
        row = graph.get(node)
        deadline = now + config.initial_ttl_coefficient * row.metadata.weight
        if deadline <= now:
            raise ValueError("initial TTL is below clock precision")
        set_deadline(graph, node, deadline)
        if not row.intensity or not config.propagation_ttl_coefficient:
            continue
        for neighbor, hops in distances(
            graph, [node], config.max_propagation_depth
        ).items():
            if neighbor not in new_ids:
                credits[neighbor].append(
                    config.propagation_ttl_coefficient
                    * row.intensity
                    * config.affective_decay_factor**hops
                )
    for node, deltas in credits.items():
        _extend(graph, node, deltas)
    return new_ids.union(credits)


def reinforce(graph: GraphRepository, node: UUID, config: MemoryConfig) -> None:
    meta = graph.get(node).metadata
    _extend(graph, node, [config.retrieval_ttl_coefficient * meta.weight])
