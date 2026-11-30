from collections import deque
from collections.abc import Collection
from dataclasses import replace
from math import fsum
from uuid import UUID

from .config import MemoryConfig
from .storage import GraphReader, GraphRepository


def distances(
    graph: GraphReader, origins: Collection[UUID], depth: int
) -> dict[UUID, int]:
    """Shortest undirected distances from any origin, through either edge type."""
    hops = dict.fromkeys(origins, 0)
    frontier = deque(hops)
    while frontier:
        node = frontier.popleft()
        distance = hops[node]
        if distance == depth:
            continue
        for edge in graph.adjacent(node):
            neighbor = edge.other(node)
            if neighbor not in hops:
                hops[neighbor] = distance + 1
                frontier.append(neighbor)
    return hops


def recalculate(
    graph: GraphRepository, targets: Collection[UUID], config: MemoryConfig
) -> None:
    for target in targets:
        row = graph.get(target)
        terms = [config.base_weight]
        for node, hops in distances(
            graph, [target], config.max_propagation_depth
        ).items():
            intensity = graph.get(node).intensity
            if intensity is not None:
                terms.append(intensity * config.affective_decay_factor**hops)
        weight = fsum(terms)
        if row.metadata.weight != weight:
            graph.put(replace(row, metadata=replace(row.metadata, weight=weight)))
