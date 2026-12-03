"""An external, process-local adapter for exercising the public ports."""

from collections.abc import Collection, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from fractions import Fraction
from math import ceil
from pathlib import Path
from threading import Lock
from uuid import UUID

from far_clock import AgentClock, ManualTimeSource
from far_contracts import AgentDuration, AgentTimestamp

from far_memory_core import (
    Action,
    Edge,
    Experience,
    Memory,
    MemoryConfig,
    NodeType,
    Pain,
    PayloadSchema,
    ReadView,
    Record,
    SearchQuery,
    SimilarityStrategy,
    StrategyKey,
    Transaction,
)


class Graph:
    def __init__(self) -> None:
        self.rows: dict[UUID, Record] = {}
        self.edges: set[Edge] = set()

    def copy(self) -> "Graph":
        other = Graph()
        other.rows = self.rows.copy()
        other.edges = self.edges.copy()
        return other

    def nodes(self) -> Collection[UUID]:
        return tuple(self.rows)

    def get(self, node: UUID) -> Record:
        return self.rows[node]

    def temporal_candidates(
        self, start: AgentTimestamp, end: AgentTimestamp, gap: AgentDuration
    ) -> Collection[UUID]:
        return self.nodes()

    def adjacent(self, node: UUID) -> Collection[Edge]:
        self.get(node)
        return tuple(e for e in self.edges if node in (e.source, e.target))

    def put(self, row: Record) -> None:
        self.rows[row.metadata.id] = row

    def link(self, edge: Edge) -> None:
        if edge.source == edge.target:
            raise ValueError("self edge")
        self.get(edge.source)
        self.get(edge.target)
        self.edges.add(edge)

    def remove(self, node: UUID) -> None:
        self.edges.difference_update(self.adjacent(node))
        del self.rows[node]


class Payloads:
    def __init__(self, items: dict[UUID, Experience]) -> None:
        self.items = items

    def get(self, node: UUID) -> Experience:
        return self.items[node]

    def put(self, node: UUID, item: Experience) -> None:
        if node in self.items:
            raise ValueError("duplicate ID")
        self.items[node] = item

    def discard(self, node: UUID) -> None:
        self.items.pop(node, None)


class ExampleStore:
    def __init__(self) -> None:
        self.writer = Lock()
        self.publication = Lock()
        self.state = Graph(), Payloads({})

    def read(self) -> ReadView:
        with self.publication:
            graph, payloads = self.state
            return ReadView(graph.copy(), Payloads(payloads.items.copy()))

    @contextmanager
    def transaction(self, *, replace: bool = False) -> Iterator[Transaction]:
        with self.writer:
            old_graph, old_payloads = self.state
            graph = Graph() if replace else old_graph.copy()
            payloads = Payloads({} if replace else old_payloads.items.copy())
            guard: AbstractContextManager[None] = nullcontext()

            def register(context: AbstractContextManager[None]) -> None:
                nonlocal guard
                guard = context

            yield Transaction(graph, payloads, register)
            prepared = graph.copy(), Payloads(payloads.items.copy())
            with self.publication:
                try:
                    with guard:
                        self.state = prepared
                except BaseException:
                    self.state = old_graph, old_payloads
                    raise


class ExampleIndex:
    def __init__(self) -> None:
        self.lock = Lock()
        self.entries: dict[UUID, tuple[StrategyKey, bytes]] = {}

    def put(self, key: StrategyKey, node: UUID, encoded: bytes) -> None:
        with self.lock:
            self.entries[node] = key, encoded

    def discard(self, node: UUID) -> None:
        with self.lock:
            self.entries.pop(node, None)

    def clear(self) -> None:
        with self.lock:
            self.entries.clear()

    def search(
        self, key: StrategyKey, sample: bytes, strategy: SimilarityStrategy
    ) -> list[tuple[UUID, float]]:
        with self.lock:
            candidates = [(n, v) for n, (k, v) in self.entries.items() if k == key]
        return [(n, strategy.similarity(sample, v)) for n, v in candidates]


class Exact:
    def encode(self, payload: bytes) -> bytes:
        return payload

    def similarity(self, sample: bytes, candidate: bytes) -> float:
        return float(sample == candidate)


def main() -> None:
    config = MemoryConfig.from_toml(Path(__file__).with_name("experimental.toml"))
    tick = ManualTimeSource()
    clock = AgentClock(tick)
    clock.start()
    store, index = ExampleStore(), ExampleIndex()
    schema = PayloadSchema("command", 1)
    memory = Memory(
        config,
        clock.view,
        unit_of_work=store,
        search_index=index,
        strategies={(NodeType.ACTION, schema): Exact()},
    )
    item = Action(
        AgentTimestamp((0) * 1_000_000_000),
        AgentTimestamp((0) * 1_000_000_000),
        schema,
        b"go",
        UUID(int=1),
    )
    with memory:
        action = memory.write(item)
        (pain,) = memory.write_batch(
            [
                Pain(
                    AgentTimestamp((1) * 1_000_000_000),
                    AgentTimestamp((1) * 1_000_000_000),
                    1,
                )
            ]
        )
        assert store.read().payloads.get(action) == item
        assert memory.get_neighbors(action)[0].node.id == pain
        before = memory.get_metadata(action)
        assert memory.retrieve(action).metadata.expires_at == before.expires_at + ceil(
            Fraction(config.retrieval_ttl_coefficient_ns) * Fraction(before.weight)
        )
        memory.drain_background()
        query = SearchQuery(
            node_type=NodeType.ACTION, limit=1, payload_schema=schema, payload=b"go"
        )
        assert memory.search(query)[0].similarity == 1
        data = memory.export_snapshot()
    clock.pause()
    memory.restore_snapshot(data)
    assert memory.export_snapshot() == data
    clock.start()
    with memory:
        tick.advance(memory.get_metadata(action).expires_at - tick.now_ns())
        assert memory.search(query) == []
        assert action not in store.read().graph.nodes()
    print("External graph, payloads, index, transactions and snapshot passed.")


if __name__ == "__main__":
    main()
