"""Exercise the installed package through public contracts with a controlled clock."""

from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from far_memory_core import (
    Action,
    AgentClock,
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
    tick = [0.0]
    clock = AgentClock(lambda: tick[0])
    clock.resume()
    schema = PayloadSchema("octets", 1)
    memory = Memory(config, clock)
    with memory:
        sensory = memory.write(SensorySnapshot(0, 0, schema, b"sample", uuid4()))
        action, _, _ = memory.write_batch(
            [Action(1, 1, schema, b"go", uuid4()), Pain(1, 1, 0.75), Bliss(1, 1, 0.25)]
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
            expires_at=result.node.expires_at
            + config.retrieval_ttl_coefficient * result.node.weight,
        )
        snapshot = memory.export_snapshot()
    clock.pause()
    restored = Memory(config, clock)
    restored.restore_snapshot(snapshot)
    assert restored.export_snapshot() == snapshot
    clock.resume()
    with restored:
        assert restored.get_metadata(action) == content.metadata
        tick[0] = content.metadata.expires_at
        assert restored.search(SearchQuery(node_type=NodeType.ACTION, limit=1)) == []
    print(
        "Public API smoke passed: writes, search, neighbors, retrieval, snapshot restore, expiration."
    )


if __name__ == "__main__":
    main()
