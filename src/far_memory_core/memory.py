from collections.abc import Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from logging import getLogger
from threading import Lock, RLock
from typing import Self
from uuid import UUID, uuid4

from far_contracts import AgentTimestamp

from . import snapshot
from .clock import Clock
from .config import MemoryConfig
from .domain import (
    Action,
    Bliss,
    Direction,
    EdgeType,
    Experience,
    MemoryNode,
    Neighbor,
    NodeMetadata,
    Pain,
    SensorySnapshot,
    integer,
)
from .expiration import Background, ExpirationQueue
from .in_memory import InMemoryUnitOfWork
from .indexing import IndexMaintenance
from .retention import initialize_batch, reinforce
from .search import (
    InMemorySearchIndex,
    Search,
    SearchIndex,
    SearchQuery,
    SearchResult,
    SimilarityStrategy,
    StrategyKey,
    TimeFilter,
)
from .storage import GraphReader, ReadView, Record, Transaction, UnitOfWork
from .topology import connect_batch
from .weight import distances, recalculate


class Memory:
    """Single writer for one authoritative store on the injected agent timeline."""

    def __init__(
        self,
        config: MemoryConfig,
        clock: Clock,
        *,
        unit_of_work: UnitOfWork | None = None,
        search_index: SearchIndex | None = None,
        strategies: Mapping[StrategyKey, SimilarityStrategy] | None = None,
        time_filter: TimeFilter | None = None,
        store_timeline_id: UUID | None = None,
    ) -> None:
        if not isinstance(config, MemoryConfig):
            raise TypeError("config must be a validated MemoryConfig")
        self._config = config
        self._clock = clock
        self._store = unit_of_work if unit_of_work is not None else InMemoryUnitOfWork()
        identity = clock.timeline_id
        if type(identity) is not UUID:
            raise ValueError("Clock timeline_id must be a UUID")
        if store_timeline_id is not None and (
            type(store_timeline_id) is not UUID or store_timeline_id != identity
        ):
            raise ValueError("store timeline does not match Clock")
        if self._store.read().graph.nodes() and store_timeline_id is None:
            raise ValueError("nonempty store requires store_timeline_id")
        self._timeline_id = identity
        self._search = Search(
            strategies or {},
            search_index if search_index is not None else InMemorySearchIndex(),
            time_filter,
        )
        self._writer = RLock()
        self._lifecycle = Lock()
        self._background: Background | None = None
        self._retiring: Background | None = None
        self._deadlines = ExpirationQueue()
        self._garbage: set[UUID] = set()
        self._cleaning = False
        self._indexing = IndexMaintenance(self._search, self._capture)

    @property
    def timeline_id(self) -> UUID:
        return self._timeline_id

    def _now(self) -> AgentTimestamp:
        if self._clock.timeline_id != self._timeline_id:
            raise RuntimeError("Clock timeline changed")
        now = self._clock.now()
        integer(now, "clock time", 0)
        if self._clock.timeline_id != self._timeline_id:
            raise RuntimeError("Clock timeline changed")
        return now

    @property
    def config(self) -> MemoryConfig:
        with self._writer:
            return self._config

    def start(self) -> None:
        with self._lifecycle, self._writer:
            self._require_stopped_workers()
            if self._background is not None:
                raise RuntimeError("memory is already running")
            self._deadlines.rebuild(self._store.read().graph)
            self._expire(self._now())
            with self._store.transaction() as tx:
                recalculate(tx.graph, tx.graph.nodes(), self.config)
            nodes = self._store.read().graph.nodes()
            self._background = Background(
                self.config.gc_interval_seconds, self._periodic_gc
            )
            self._schedule_cleanup()
            self._begin_reindex(nodes, self._background)

    def stop(self) -> None:
        with self._lifecycle:
            with self._writer:
                if self._background is not None:
                    self._retiring, self._background = self._background, None
            if self._retiring is not None:
                self._retiring.close()
                self._retiring = None

    def _require_stopped_workers(self) -> None:
        if self._retiring is not None:
            raise RuntimeError("retry stop() to finish worker shutdown")

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def _require_running(self) -> Background:
        if self._background is None:
            raise RuntimeError("memory is offline")
        return self._background

    def _expire(self, now: AgentTimestamp) -> None:
        integer(now, "clock time", 0)
        graph = self._store.read().graph
        try:
            due = self._deadlines.due(now, graph)
            if not due:
                return
            with self._store.transaction() as tx:
                affected = distances(tx.graph, due, self.config.max_propagation_depth)
                for node in due:
                    tx.graph.remove(node)
                recalculate(tx.graph, affected.keys() - due, self.config)
                pending = self._garbage | due
        except BaseException:
            self._deadlines.rebuild(graph)
            raise
        self._garbage = pending
        self._schedule_cleanup()

    def _schedule_cleanup(self) -> None:
        if self._garbage and self._background is not None and not self._cleaning:
            self._cleaning = True
            try:
                self._background.submit(self._cleanup)
            except Exception:
                self._cleaning = False
                getLogger(__name__).exception("could not schedule physical cleanup")

    def _cleanup(self) -> None:
        try:
            with self._writer:
                doomed = self._garbage.copy()
                with self._store.transaction() as tx:
                    for node in doomed:
                        tx.payloads.discard(node)
            for node in doomed:
                self._indexing.forget(node)
            with self._writer:
                self._garbage.difference_update(doomed)
        finally:
            with self._writer:
                self._cleaning = False
        with self._writer:
            self._schedule_cleanup()

    def _periodic_gc(self) -> None:
        with self._writer:
            if self._background is not None:
                self.collect_garbage()

    def collect_garbage(self) -> None:
        with self._writer:
            self._require_running()
            self._expire(self._now())
            self._schedule_cleanup()

    def drain_background(self) -> None:
        """Wait for maintenance queued before this call."""
        with self._lifecycle:
            if self._background is None:
                raise RuntimeError("memory is offline")
            self._background.drain()

    def rebuild_index(self) -> None:
        with self._writer:
            background = self._require_running()
            self._begin_reindex(self._capture().graph.nodes(), background)

    def _begin_reindex(self, nodes: Collection[UUID], background: Background) -> None:
        self._indexing.ready.clear()
        try:
            background.submit(self._indexing.reset)
        except Exception:
            getLogger(__name__).exception("could not schedule index rebuild")
            return
        self._indexing.enqueue(nodes, background.submit)

    def retry_indexing(self) -> None:
        with self._writer:
            background = self._require_running()
            self._expire(self._now())
            if not self._indexing.ready.is_set():
                self.rebuild_index()
            else:
                self._indexing.enqueue(self._indexing.failed(), background.submit)

    def write(self, experience: Experience) -> UUID:
        return self.write_batch([experience])[0]

    def export_snapshot(self) -> bytes:
        with self._writer:
            now = self._now()
            if self._background is None:
                self._deadlines.rebuild(self._store.read().graph)
            self._expire(now)
            view, config = self._store.read(), self.config
        return snapshot.export(view, now, config, self._timeline_id)

    def restore_snapshot(
        self, data: bytes, *, config: MemoryConfig | None = None
    ) -> None:
        with self._lifecycle, self._writer:
            self._require_stopped_workers()
            if self._background is not None:
                raise RuntimeError("stop memory before restoring a snapshot")
            staged = snapshot.decode(data)
            effective = staged.config if config is None else config
            if not isinstance(effective, MemoryConfig):
                raise TypeError("config must be a validated MemoryConfig")
            queue = ExpirationQueue()
            if staged.timeline_id != self._timeline_id or self._now() != staged.clock:
                raise ValueError(
                    "snapshot timeline/time does not match the host-restored Clock"
                )
            with self._store.transaction(replace=True) as tx:
                for node, (row, item) in staged.nodes.items():
                    tx.graph.put(row)
                    tx.payloads.put(node, item)
                for edge in staged.edges:
                    tx.graph.link(edge)
                recalculate(tx.graph, tx.graph.nodes(), effective)
                queue.rebuild(tx.graph)
            self._config = effective
            self._deadlines = queue
            self._garbage.clear()
            self._indexing.ready.clear()

    @contextmanager
    def _deadline_transaction(self) -> Iterator[Transaction]:
        # The writer lock hides staged heap entries until both stores commit.
        try:
            with self._store.transaction() as tx:
                yield tx
        except BaseException:
            self._deadlines.rebuild(self._store.read().graph)
            raise

    def write_batch(self, experiences: Sequence[Experience]) -> list[UUID]:
        items = tuple(experiences)
        if any(type(x) not in (SensorySnapshot, Action, Pain, Bliss) for x in items):
            raise ValueError("unrecognized experience")
        with self._writer:
            background = self._require_running()
            now = self._now()
            self._expire(now)
            ids = [uuid4() for _ in items]
            with self._deadline_transaction() as tx:
                for node, item in zip(ids, items, strict=True):
                    tx.payloads.put(node, item)
                    tx.graph.put(Record.new(node, item, now))
                connect_batch(tx.graph, ids, self.config.max_transition_gap_ns)
                affected = distances(tx.graph, ids, self.config.max_propagation_depth)
                recalculate(tx.graph, affected.keys(), self.config)
                changed = initialize_batch(tx.graph, ids, now, self.config)
                deadlines = [(tx.graph.get(n).metadata.expires_at, n) for n in changed]
                self._deadlines.update(deadlines)
            self._indexing.enqueue(ids, background.submit)
            return ids

    def _read(self) -> ReadView:
        with self._writer:
            self._require_running()
            return self._capture()

    def _capture(self) -> ReadView:
        with self._writer:
            self._expire(self._now())
            return self._store.read()

    def get_metadata(self, node_id: UUID) -> NodeMetadata:
        return self._read().graph.get(node_id).metadata

    def search(self, query: SearchQuery) -> list[SearchResult]:
        with self._writer:
            generation = self._require_running()

        def live_graph() -> GraphReader:
            with self._writer:
                if self._background is not generation:
                    raise RuntimeError("memory restarted during search")
                return self._capture().graph

        return self._search.query(query, live_graph, self._indexing.ready.is_set)

    def get_neighbors(self, node_id: UUID) -> list[Neighbor]:
        graph = self._read().graph
        neighbors = []
        for edge in graph.adjacent(node_id):
            direction = Direction.UNDIRECTED
            if edge.type == EdgeType.TRANSITION:
                direction = (
                    Direction.OUTGOING if edge.source == node_id else Direction.INCOMING
                )
            neighbors.append(
                Neighbor(graph.get(edge.other(node_id)).metadata, edge.type, direction)
            )
        return neighbors

    def retrieve(self, node_id: UUID) -> MemoryNode:
        with self._writer:
            self._require_running()
            self._expire(self._now())
            with self._deadline_transaction() as tx:
                previous = tx.graph.get(node_id).metadata.expires_at
                item = tx.payloads.get(node_id)
                reinforce(tx.graph, node_id, self.config)
                result = MemoryNode(tx.graph.get(node_id).metadata, item)
                if result.metadata.expires_at != previous:
                    self._deadlines.update([(result.metadata.expires_at, node_id)])
            return result
