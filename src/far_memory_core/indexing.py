from collections.abc import Callable, Collection
from functools import partial
from logging import getLogger
from threading import Event, Lock
from uuid import UUID

from .domain import Action, SensorySnapshot
from .search import Search
from .storage import ReadView


class IndexMaintenance:
    """One maintenance worker writes the derived index. Searches can run concurrently."""

    def __init__(self, search: Search, capture: Callable[[], ReadView]) -> None:
        self.search = search
        self.capture = capture
        self.ready = Event()
        self._lock = Lock()
        self._failed: set[UUID] = set()

    def failed(self) -> set[UUID]:
        with self._lock:
            return self._failed.copy()

    def forget(self, node: UUID) -> None:
        self.search.index.discard(node)
        with self._lock:
            self._failed.discard(node)

    def reset(self) -> None:
        self.ready.clear()
        self.search.index.clear()
        with self._lock:
            self._failed.clear()
        self.ready.set()

    def enqueue(
        self, nodes: Collection[UUID], submit: Callable[[Callable[[], None]], None]
    ) -> None:
        if self.search.strategies:
            for node in nodes:
                try:
                    submit(partial(self._index_one, node))
                except Exception:
                    self._record_failure(node)

    def _record_failure(self, node: UUID) -> None:
        with self._lock:
            self._failed.add(node)
        getLogger(__name__).exception("indexing failed for %s", node)

    def _index_one(self, node: UUID) -> None:
        try:
            view = self.capture()
            if node not in view.graph.nodes():
                return
            row = view.graph.get(node)
            if row.schema is None:
                return
            key = row.metadata.type, row.schema
            strategy = self.search.strategies.get(key)
            if strategy is None:
                return
            item = view.payloads.get(node)
            if not isinstance(item, (Action, SensorySnapshot)):
                raise ValueError("fragment content missing")
            encoded = strategy.encode(item.payload)
            if node not in self.capture().graph.nodes():
                return
            self.search.index.put(key, node, encoded)
            if node not in self.capture().graph.nodes():
                self.forget(node)
            with self._lock:
                self._failed.discard(node)
        except Exception:
            self._record_failure(node)
