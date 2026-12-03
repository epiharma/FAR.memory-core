"""Ports for consistent read snapshots and atomic graph/payload transactions."""

from collections.abc import Callable, Collection
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from far_contracts import AgentDuration, AgentTimestamp

from .domain import (
    Action,
    Bliss,
    EdgeType,
    Experience,
    NodeMetadata,
    Pain,
    PayloadSchema,
    SensorySnapshot,
)


@dataclass(frozen=True, slots=True)
class Record:
    metadata: NodeMetadata
    schema: PayloadSchema | None
    intensity: float | None

    @classmethod
    def new(cls, node_id: UUID, item: Experience, now: AgentTimestamp) -> "Record":
        meta = NodeMetadata(
            node_id,
            item.type,
            item.started_at,
            item.ended_at,
            now,
            now,
            0.0,
            item.sensor_id if isinstance(item, SensorySnapshot) else None,
            item.actuator_id if isinstance(item, Action) else None,
        )
        return cls(
            meta,
            item.payload_schema
            if isinstance(item, (Action, SensorySnapshot))
            else None,
            item.intensity if isinstance(item, (Pain, Bliss)) else None,
        )


@dataclass(frozen=True, slots=True)
class Edge:
    source: UUID
    target: UUID
    type: EdgeType

    def other(self, node: UUID) -> UUID:
        return self.target if node == self.source else self.source


class GraphReader(Protocol):
    def get(self, node: UUID) -> Record: ...
    def nodes(self) -> Collection[UUID]: ...
    def temporal_candidates(
        self, start: AgentTimestamp, end: AgentTimestamp, gap: AgentDuration
    ) -> Collection[UUID]:
        """Return a superset of overlaps and eligible predecessors."""
        ...

    def adjacent(self, node: UUID) -> Collection[Edge]: ...


class GraphRepository(GraphReader, Protocol):
    def put(self, row: Record) -> None: ...
    def link(self, edge: Edge) -> None: ...
    def remove(self, node: UUID) -> None: ...


class PayloadReader(Protocol):
    def get(self, node: UUID) -> Experience: ...


class PayloadRepository(PayloadReader, Protocol):
    def put(self, node: UUID, item: Experience) -> None: ...
    def discard(self, node: UUID) -> None: ...


@dataclass(frozen=True, slots=True)
class ReadView:
    graph: GraphReader
    payloads: PayloadReader


@dataclass(frozen=True, slots=True)
class Transaction:
    graph: GraphRepository
    payloads: PayloadRepository
    # Optional adapter hook. Hold the guard across publication and roll back
    # the store before releasing readers if the guard fails on exit.
    guard_publication: Callable[[AbstractContextManager[None]], None] | None = None


class UnitOfWork(Protocol):
    def read(self) -> ReadView:
        """Pin an immutable graph and payload generation."""
        ...

    def transaction(
        self, *, replace: bool = False
    ) -> AbstractContextManager[Transaction]:
        """Publish both stores on successful exit. replace starts from empty storage."""
        ...
