"""Immutable input and public read contracts for the Python binding."""

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from typing import ClassVar
from uuid import UUID

from far_contracts import AgentTimestamp

NodeId = UUID


def number(value: float, name: str) -> float:
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def integer(value: int, name: str, minimum: int) -> None:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


def unit(value: float, name: str) -> float:
    value = number(value, name)
    if not 0 <= value <= 1:
        raise ValueError(f"{name} must be in [0, 1]")
    return value


class NodeType(StrEnum):
    SENSORY = "SensorySnapshot"
    ACTION = "Action"
    PAIN = "Pain"
    BLISS = "Bliss"


class EdgeType(StrEnum):
    COTEMPORAL = "CoTemporal"
    TRANSITION = "Transition"


class Direction(StrEnum):
    INCOMING = "Incoming"
    OUTGOING = "Outgoing"
    UNDIRECTED = "Undirected"


@dataclass(frozen=True, slots=True)
class PayloadSchema:
    name: str
    version: int

    def __post_init__(self) -> None:
        if type(self.name) is not str or not self.name.strip():
            raise ValueError("schema name must be nonempty")
        integer(self.version, "schema version", 1)


@dataclass(frozen=True, slots=True)
class _Interval:
    started_at: AgentTimestamp
    ended_at: AgentTimestamp
    type: ClassVar[NodeType]

    def __post_init__(self) -> None:
        integer(self.started_at, "started_at", 0)
        integer(self.ended_at, "ended_at", 0)
        if self.started_at > self.ended_at:
            raise ValueError("started_at exceeds ended_at")


@dataclass(frozen=True, slots=True)
class _Fragment(_Interval):
    payload_schema: PayloadSchema
    payload: bytes

    def __post_init__(self) -> None:
        _Interval.__post_init__(self)
        if (
            type(self.payload_schema) is not PayloadSchema
            or type(self.payload) is not bytes
        ):
            raise ValueError("fragment requires a versioned schema and immutable bytes")


@dataclass(frozen=True, slots=True)
class SensorySnapshot(_Fragment):
    sensor_id: UUID
    type: ClassVar[NodeType] = NodeType.SENSORY

    def __post_init__(self) -> None:
        _Fragment.__post_init__(self)
        if type(self.sensor_id) is not UUID:
            raise ValueError("sensor_id must be a UUID")


@dataclass(frozen=True, slots=True)
class Action(_Fragment):
    actuator_id: UUID
    type: ClassVar[NodeType] = NodeType.ACTION

    def __post_init__(self) -> None:
        _Fragment.__post_init__(self)
        if type(self.actuator_id) is not UUID:
            raise ValueError("actuator_id must be a UUID")


@dataclass(frozen=True, slots=True)
class _Affect(_Interval):
    intensity: float

    def __post_init__(self) -> None:
        _Interval.__post_init__(self)
        unit(self.intensity, "intensity")


@dataclass(frozen=True, slots=True)
class Pain(_Affect):
    type: ClassVar[NodeType] = NodeType.PAIN


@dataclass(frozen=True, slots=True)
class Bliss(_Affect):
    type: ClassVar[NodeType] = NodeType.BLISS


Experience = SensorySnapshot | Action | Pain | Bliss


@dataclass(frozen=True, slots=True)
class NodeMetadata:
    id: UUID
    type: NodeType
    started_at: AgentTimestamp
    ended_at: AgentTimestamp
    created_at: AgentTimestamp
    expires_at: AgentTimestamp
    weight: float
    sensor_id: UUID | None = None
    actuator_id: UUID | None = None

    def __post_init__(self) -> None:
        for field in ("started_at", "ended_at", "created_at", "expires_at"):
            integer(getattr(self, field), field, 0)


@dataclass(frozen=True, slots=True)
class Neighbor:
    node: NodeMetadata
    edge_type: EdgeType
    direction: Direction


@dataclass(frozen=True, slots=True)
class MemoryNode:
    metadata: NodeMetadata
    experience: Experience
