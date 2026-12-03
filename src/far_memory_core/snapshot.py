"""Portable JSON v2: exact ns and timeline metadata, without Clock control."""

import base64
import json
from dataclasses import asdict, dataclass, fields, replace
from itertools import combinations
from typing import Any
from uuid import UUID

from far_contracts import AgentTimestamp

from .config import MemoryConfig
from .domain import (
    Action,
    Bliss,
    EdgeType,
    Experience,
    NodeType,
    Pain,
    PayloadSchema,
    SensorySnapshot,
    integer,
)
from .storage import Edge, ReadView, Record
from .topology import overlaps


def export(
    view: ReadView, clock_time: AgentTimestamp, config: MemoryConfig, timeline_id: UUID
) -> bytes:
    nodes = []
    edges: set[tuple[str, str, str]] = set()
    for node in sorted(view.graph.nodes()):
        meta = view.graph.get(node).metadata
        item = view.payloads.get(node)
        row: dict[str, object] = {
            "id": str(node),
            "type": item.type.value,
            "started_at": item.started_at,
            "ended_at": item.ended_at,
            "created_at": meta.created_at,
            "expires_at": meta.expires_at,
        }
        if isinstance(item, (Pain, Bliss)):
            row["intensity"] = item.intensity
        else:
            row["payload_schema"] = asdict(item.payload_schema)
            row["payload"] = base64.b64encode(item.payload).decode("ascii")
            if isinstance(item, Action):
                row["actuator_id"] = str(item.actuator_id)
            else:
                row["sensor_id"] = str(item.sensor_id)
        nodes.append(row)
        edges.update(
            (str(e.source), str(e.target), e.type.value)
            for e in view.graph.adjacent(node)
        )
    document = {
        "version": 2,
        "time_unit": "ns",
        "clock": {"timeline_id": str(timeline_id), "elapsed_ns": clock_time},
        "config": asdict(config),
        "nodes": nodes,
        "edges": [dict(source=a, target=b, type=t) for a, b, t in sorted(edges)],
    }
    return json.dumps(
        document, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


class InvalidSnapshot(ValueError):
    pass


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise InvalidSnapshot("duplicate JSON field")
    return result


def _fields(value: object, names: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != names:
        raise InvalidSnapshot(f"expected exactly these fields: {sorted(names)}")
    return value


def _uuid(value: object) -> UUID:
    if not isinstance(value, str):
        raise InvalidSnapshot("UUID must be a string")
    return UUID(value)


@dataclass(frozen=True)
class Snapshot:
    clock: AgentTimestamp
    timeline_id: UUID
    config: MemoryConfig
    nodes: dict[UUID, tuple[Record, Experience]]
    edges: list[Edge]


def _decode_node(raw: object, clock_time: AgentTimestamp) -> tuple[Record, Experience]:
    if not isinstance(raw, dict):
        raise InvalidSnapshot("invalid node")
    kind = NodeType(raw["type"])
    common = {"id", "type", "started_at", "ended_at", "created_at", "expires_at"}
    start, end = raw["started_at"], raw["ended_at"]
    item: Experience
    if kind in (NodeType.PAIN, NodeType.BLISS):
        _fields(raw, common | {"intensity"})
        item = (Pain if kind is NodeType.PAIN else Bliss)(start, end, raw["intensity"])
    else:
        device = "sensor_id" if kind is NodeType.SENSORY else "actuator_id"
        _fields(raw, common | {device, "payload_schema", "payload"})
        schema = PayloadSchema(**_fields(raw["payload_schema"], {"name", "version"}))
        if not isinstance(raw["payload"], str):
            raise InvalidSnapshot("expected base64 string")
        payload = base64.b64decode(raw["payload"], validate=True)
        cls = SensorySnapshot if kind is NodeType.SENSORY else Action
        item = cls(start, end, schema, payload, _uuid(raw[device]))
    integer(raw["created_at"], "created_at", 0)
    integer(raw["expires_at"], "expires_at", 0)
    created = AgentTimestamp(raw["created_at"])
    expires = AgentTimestamp(raw["expires_at"])
    if created > clock_time or expires <= clock_time:
        raise InvalidSnapshot("snapshot must contain only nodes live at its clock time")
    row = Record.new(_uuid(raw["id"]), item, created)
    return replace(row, metadata=replace(row.metadata, expires_at=expires)), item


def decode(data: bytes) -> Snapshot:
    try:
        raw_document = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
        if (
            not isinstance(raw_document, dict)
            or type(raw_document.get("version")) is not int
            or raw_document["version"] != 2
        ):
            raise InvalidSnapshot("unsupported snapshot version")
        doc = _fields(
            raw_document, {"version", "time_unit", "clock", "config", "nodes", "edges"}
        )
        if doc["time_unit"] != "ns":
            raise InvalidSnapshot("snapshot time_unit must be ns")
        clock = _fields(doc["clock"], {"timeline_id", "elapsed_ns"})
        integer(clock["elapsed_ns"], "elapsed_ns", 0)
        clock_time = AgentTimestamp(clock["elapsed_ns"])
        timeline_id = _uuid(clock["timeline_id"])
        config = MemoryConfig(
            **_fields(doc["config"], {f.name for f in fields(MemoryConfig)})
        )
        if not isinstance(doc["nodes"], list) or not isinstance(doc["edges"], list):
            raise InvalidSnapshot("nodes and edges must be arrays")
        nodes: dict[UUID, tuple[Record, Experience]] = {}
        for raw in doc["nodes"]:
            row, item = _decode_node(raw, clock_time)
            if row.metadata.id in nodes:
                raise InvalidSnapshot("duplicate node ID")
            nodes[row.metadata.id] = row, item
        pairs = set()
        edges = []
        predecessors: dict[UUID, set[UUID]] = {}
        for raw in doc["edges"]:
            edge = _fields(raw, {"source", "target", "type"})
            a, b = _uuid(edge["source"]), _uuid(edge["target"])
            kind = EdgeType(edge["type"])
            pair = tuple(sorted((a, b)))
            if a == b or pair in pairs:
                raise InvalidSnapshot("self edge or duplicate endpoint pair")
            left, right = nodes[a][0].metadata, nodes[b][0].metadata
            if (kind is EdgeType.COTEMPORAL) != overlaps(left, right):
                raise InvalidSnapshot("edge type conflicts with experience times")
            if kind is EdgeType.TRANSITION and (
                left.ended_at > right.started_at or left.created_at > right.created_at
            ):
                raise InvalidSnapshot("transition has no eligible predecessor")
            pairs.add(pair)
            if kind is EdgeType.COTEMPORAL:
                a, b = pair
            else:
                predecessors.setdefault(b, set()).add(a)
            edges.append(Edge(a, b, kind))
        for a, b in combinations(sorted(nodes), 2):
            if (a, b) in pairs:
                continue
            left, right = nodes[a][0].metadata, nodes[b][0].metadata
            if overlaps(left, right):
                raise InvalidSnapshot("missing CoTemporal edge")
            # A touching predecessor already present at the write is eligible
            # under every historical gap and ties for the latest possible end.
            if (
                left.created_at < right.created_at and left.ended_at == right.started_at
            ) or (
                right.created_at < left.created_at and right.ended_at == left.started_at
            ):
                raise InvalidSnapshot("missing zero-gap predecessor")
        for target, sources in predecessors.items():
            end_times = {nodes[n][0].metadata.ended_at for n in sources}
            if len(end_times) != 1:
                raise InvalidSnapshot("incoming predecessors must have equal end times")
            latest = end_times.pop()
            successor = nodes[target][0].metadata
            # A surviving node created strictly earlier was present at write time.
            # Equal creation timestamps alone cannot identify an atomic batch.
            for candidate, (row, _) in nodes.items():
                meta = row.metadata
                if (
                    meta.created_at < successor.created_at
                    and candidate not in sources
                    and latest <= meta.ended_at <= successor.started_at
                    and not overlaps(meta, successor)
                ):
                    raise InvalidSnapshot(
                        "transition omits a known eligible predecessor"
                    )
        return Snapshot(clock_time, timeline_id, config, nodes, edges)
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        if isinstance(exc, InvalidSnapshot):
            raise
        raise InvalidSnapshot(str(exc)) from exc
