from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from threading import Lock
from typing import Protocol
from uuid import UUID

from far_contracts import AgentTimestamp

from .domain import NodeMetadata, NodeType, PayloadSchema, integer, unit
from .storage import GraphReader, Record

StrategyKey = tuple[NodeType, PayloadSchema]
TimeFilter = Callable[
    [NodeMetadata, AgentTimestamp | None, AgentTimestamp | None], bool
]


def started_in_window(
    node: NodeMetadata, lower: AgentTimestamp | None, upper: AgentTimestamp | None
) -> bool:
    """Optional Python policy: select starts in [lower, upper)."""
    return (lower is None or lower <= node.started_at) and (
        upper is None or node.started_at < upper
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchQuery:
    node_type: NodeType
    limit: int
    payload: bytes | None = None
    payload_schema: PayloadSchema | None = None
    sensor_id: UUID | None = None
    actuator_id: UUID | None = None
    time_from: AgentTimestamp | None = None
    time_to: AgentTimestamp | None = None
    min_similarity: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.node_type, NodeType):
            raise ValueError("node_type is required")
        integer(self.limit, "limit", 0)
        if (
            self.payload_schema is not None
            and type(self.payload_schema) is not PayloadSchema
        ):
            raise ValueError("invalid payload schema")
        if self.payload is not None:
            if type(self.payload) is not bytes or self.payload_schema is None:
                raise ValueError("payload search needs immutable bytes and a schema")
            if self.node_type not in (NodeType.SENSORY, NodeType.ACTION):
                raise ValueError("affective sample search has no approved contract")
        for device in (self.sensor_id, self.actuator_id):
            if device is not None and type(device) is not UUID:
                raise ValueError("device filters require UUIDs")
        for bound in (self.time_from, self.time_to):
            if bound is not None:
                integer(bound, "time bound", 0)
        if (
            self.time_from is not None
            and self.time_to is not None
            and self.time_from > self.time_to
        ):
            raise ValueError("reversed time bounds")
        if self.min_similarity is not None:
            unit(self.min_similarity, "min_similarity")
            if self.payload is None:
                raise ValueError("a similarity threshold requires a sample")


@dataclass(frozen=True, slots=True)
class SearchResult:
    node: NodeMetadata
    similarity: float | None


class SimilarityStrategy(Protocol):
    def encode(self, payload: bytes) -> bytes: ...
    def similarity(self, sample: bytes, candidate: bytes) -> float:
        """Compare two encoded samples and normalize the result to [0, 1]."""
        ...


class SearchIndex(Protocol):
    """Derived, thread-safe storage; candidate results may lag the live graph."""

    def put(self, key: StrategyKey, node: UUID, encoded: bytes) -> None: ...
    def discard(self, node: UUID) -> None: ...
    def clear(self) -> None: ...
    def search(
        self, key: StrategyKey, sample: bytes, strategy: SimilarityStrategy
    ) -> Iterable[tuple[UUID, float]]: ...


class InMemorySearchIndex:
    def __init__(self) -> None:
        self._lock = Lock()
        self._entries: dict[UUID, tuple[StrategyKey, bytes]] = {}

    def put(self, key: StrategyKey, node: UUID, encoded: bytes) -> None:
        with self._lock:
            self._entries[node] = key, encoded

    def discard(self, node: UUID) -> None:
        with self._lock:
            self._entries.pop(node, None)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def search(
        self, key: StrategyKey, sample: bytes, strategy: SimilarityStrategy
    ) -> Iterable[tuple[UUID, float]]:
        with self._lock:
            entries = tuple(
                (n, data) for n, (k, data) in self._entries.items() if k == key
            )
        return [(n, strategy.similarity(sample, data)) for n, data in entries]


class Search:
    def __init__(
        self,
        strategies: Mapping[StrategyKey, SimilarityStrategy],
        index: SearchIndex,
        time_filter: TimeFilter | None,
    ) -> None:
        self.strategies = dict(strategies)
        self.index = index
        self._time_filter = time_filter

    def _matches(self, row: Record, query: SearchQuery) -> bool:
        m = row.metadata
        if query.time_from is not None or query.time_to is not None:
            assert self._time_filter is not None
            if not self._time_filter(m, query.time_from, query.time_to):
                return False
        return (
            m.type == query.node_type
            and (query.payload_schema is None or row.schema == query.payload_schema)
            and (query.sensor_id is None or m.sensor_id == query.sensor_id)
            and (query.actuator_id is None or m.actuator_id == query.actuator_id)
        )

    def query(
        self,
        query: SearchQuery,
        live_graph: Callable[[], GraphReader],
        index_ready: Callable[[], bool],
    ) -> list[SearchResult]:
        graph = live_graph()
        if (
            query.time_from is not None or query.time_to is not None
        ) and self._time_filter is None:
            raise ValueError("supply a time_filter policy for bounded searches")
        if query.limit == 0:
            return []
        if query.payload is None:
            results = []
            for node in graph.nodes():
                row = graph.get(node)
                if self._matches(row, query):
                    results.append(SearchResult(row.metadata, None))
                    if len(results) >= query.limit:
                        break
            return results
        assert query.payload_schema is not None
        key = query.node_type, query.payload_schema
        strategy = self.strategies[key]
        if not index_ready():
            return []
        candidates = list(
            self.index.search(key, strategy.encode(query.payload), strategy)
        )
        # Pin the authoritative graph after the potentially slow index operation.
        graph = live_graph()
        matches: dict[UUID, float] = {}
        for node, score in candidates:
            if node in graph.nodes() and self._matches(graph.get(node), query):
                score = unit(score, "similarity")
                if query.min_similarity is None or query.min_similarity <= score:
                    matches[node] = max(score, matches.get(node, score))
        ranked = sorted(matches, key=matches.__getitem__, reverse=True)[: query.limit]
        return [
            SearchResult(graph.get(node).metadata, matches[node]) for node in ranked
        ]
