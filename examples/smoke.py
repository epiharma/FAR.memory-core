"""Exercise the installed package through public contracts with a controlled clock."""

from dataclasses import replace
from fractions import Fraction
from math import ceil
from pathlib import Path
from uuid import uuid4

from far_clock import AgentClock, ManualTimeSource
from far_contracts import AgentTimestamp

from far_memory_core import (
    Action,
    Bliss,
    Memory,
    MemoryConfig,
    NodeType,
    Pain,
    PayloadSchema,
    SearchQuery,
    SensorySnapshot,
)


def main() -> None:
    config = MemoryConfig.from_toml(Path(__file__).with_name("experimental.toml"))
    tick = ManualTimeSource()
    clock = AgentClock(tick)
    clock.start()
    schema = PayloadSchema("octets", 1)
    memory = Memory(config, clock.view)
    with memory:
        sensory = memory.write(
            SensorySnapshot(
                AgentTimestamp((0) * 1_000_000_000),
                AgentTimestamp((0) * 1_000_000_000),
                schema,
                b"sample",
                uuid4(),
            )
        )
        action, _, _ = memory.write_batch(
            [
                Action(
                    AgentTimestamp((1) * 1_000_000_000),
                    AgentTimestamp((1) * 1_000_000_000),
                    schema,
                    b"go",
                    uuid4(),
                ),
                Pain(
                    AgentTimestamp((1) * 1_000_000_000),
                    AgentTimestamp((1) * 1_000_000_000),
                    0.75,
                ),
                Bliss(
                    AgentTimestamp((1) * 1_000_000_000),
                    AgentTimestamp((1) * 1_000_000_000),
                    0.25,
                ),
            ]
        )
        (result,) = memory.search(SearchQuery(node_type=NodeType.ACTION, limit=1))
        assert result.node == memory.get_metadata(action)
        assert any(n.node.id == action for n in memory.get_neighbors(sensory))
        content = memory.retrieve(action)
        assert (
            isinstance(content.experience, Action)
            and content.experience.payload == b"go"
        )
        assert content.metadata == replace(
            result.node,
            expires_at=AgentTimestamp(
                result.node.expires_at
                + ceil(
                    Fraction(config.retrieval_ttl_coefficient_ns)
                    * Fraction(result.node.weight)
                )
            ),
        )
        snapshot = memory.export_snapshot()
    clock.pause()
    restored = Memory(config, clock.view)
    restored.restore_snapshot(snapshot)
    assert restored.export_snapshot() == snapshot
    clock.start()
    with restored:
        assert restored.get_metadata(action) == content.metadata
        tick.advance(content.metadata.expires_at - tick.now_ns())
        assert restored.search(SearchQuery(node_type=NodeType.ACTION, limit=1)) == []
    print(
        "Public API smoke passed: writes, search, neighbors, retrieval, snapshot restore, expiration."
    )


if __name__ == "__main__":
    main()
