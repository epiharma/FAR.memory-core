from collections.abc import Collection
from uuid import UUID

from far_contracts import AgentDuration, AgentTimestamp

from .domain import EdgeType, NodeMetadata
from .storage import Edge, GraphRepository


def overlaps(a: NodeMetadata, b: NodeMetadata) -> bool:
    if a.started_at == a.ended_at:
        if b.started_at == b.ended_at:
            return a.started_at == b.started_at
        return b.started_at <= a.started_at < b.ended_at
    if b.started_at == b.ended_at:
        return a.started_at <= b.started_at < a.ended_at
    return max(a.started_at, b.started_at) < min(a.ended_at, b.ended_at)


def connect_batch(
    graph: GraphRepository, new: Collection[UUID], gap: AgentDuration
) -> None:
    for target in new:
        current = graph.get(target).metadata
        predecessors: list[UUID] = []
        latest: AgentTimestamp | None = None
        for source in graph.temporal_candidates(
            current.started_at, current.ended_at, gap
        ):
            if source == target:
                continue
            candidate = graph.get(source).metadata
            if overlaps(candidate, current):
                left, right = sorted((source, target))
                graph.link(Edge(left, right, EdgeType.COTEMPORAL))
            elif 0 <= current.started_at - candidate.ended_at <= gap:
                if latest is None or candidate.ended_at > latest:
                    latest = candidate.ended_at
                    predecessors.clear()
                if candidate.ended_at == latest:
                    predecessors.append(source)
        for source in predecessors:
            graph.link(Edge(source, target, EdgeType.TRANSITION))
