"""Copy-on-write in-memory storage. Payload bytes are never deep-copied."""

from collections.abc import Collection, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from threading import Lock
from uuid import UUID

from far_contracts import AgentDuration, AgentTimestamp

from .domain import Experience
from .storage import Edge, ReadView, Record, Transaction


class _GraphView:
    def __init__(
        self, rows: dict[UUID, Record], links: dict[UUID, frozenset[Edge]]
    ) -> None:
        self._rows = rows
        self._links = links

    def get(self, node: UUID) -> Record:
        return self._rows[node]

    def nodes(self) -> Collection[UUID]:
        return self._rows.keys()

    def adjacent(self, node: UUID) -> frozenset[Edge]:
        return self._links[node]

    def temporal_candidates(
        self, start: AgentTimestamp, end: AgentTimestamp, gap: AgentDuration
    ) -> Collection[UUID]:
        return [
            node
            for node, row in self._rows.items()
            if row.metadata.started_at <= end and start - row.metadata.ended_at <= gap
        ]


class _Graph(_GraphView):
    def put(self, row: Record) -> None:
        node = row.metadata.id
        self._rows[node] = row
        self._links.setdefault(node, frozenset())

    def link(self, edge: Edge) -> None:
        if edge.source == edge.target:
            raise ValueError("self edge")
        for endpoint in (edge.source, edge.target):
            self._links[endpoint] |= {edge}

    def remove(self, node: UUID) -> None:
        for edge in self._links.pop(node):
            self._links[edge.other(node)] -= {edge}
        del self._rows[node]


class _PayloadView:
    def __init__(self, items: dict[UUID, Experience]) -> None:
        self._items = items

    def get(self, node: UUID) -> Experience:
        return self._items[node]


class _Payloads(_PayloadView):
    def put(self, node: UUID, item: Experience) -> None:
        if node in self._items:
            raise ValueError("duplicate payload ID")
        self._items[node] = item

    def discard(self, node: UUID) -> None:
        self._items.pop(node, None)


class InMemoryUnitOfWork:
    def __init__(self) -> None:
        self._writer = Lock()
        self._publication = Lock()
        self._rows: dict[UUID, Record] = {}
        self._links: dict[UUID, frozenset[Edge]] = {}
        self._items: dict[UUID, Experience] = {}

    def read(self) -> ReadView:
        with self._publication:
            return ReadView(
                _GraphView(self._rows, self._links), _PayloadView(self._items)
            )

    @contextmanager
    def transaction(self, *, replace: bool = False) -> Iterator[Transaction]:
        with self._writer:
            rows = {} if replace else self._rows.copy()
            links = {} if replace else self._links.copy()
            items = {} if replace else self._items.copy()
            guard: AbstractContextManager[None] = nullcontext()

            def guard_publication(context: AbstractContextManager[None]) -> None:
                nonlocal guard
                guard = context

            yield Transaction(_Graph(rows, links), _Payloads(items), guard_publication)
            # Retained transaction handles cannot edit the published generation.
            prepared = rows.copy(), links.copy(), items.copy()
            with self._publication:
                previous = self._rows, self._links, self._items
                try:
                    with guard:
                        self._rows, self._links, self._items = prepared
                except BaseException:
                    self._rows, self._links, self._items = previous
                    raise
