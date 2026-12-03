from math import ceil
from uuid import uuid4

import pytest

from far_memory_core.domain import Bliss, Direction, Pain
from far_memory_core.memory import Memory


def test_read_contracts(clock, config):
    with Memory(config, clock.view) as memory:
        a, b, c = memory.write_batch([Pain(0, 0, 1), Bliss(1, 1, 0.5), Pain(1, 1, 0.2)])
        meta = memory.get_metadata(a)
        assert not hasattr(meta, "intensity") and not hasattr(meta, "payload")
        assert {n.direction for n in memory.get_neighbors(a)} == {Direction.OUTGOING}
        assert {n.node.id: n.direction for n in memory.get_neighbors(b)} == {
            a: Direction.INCOMING,
            c: Direction.UNDIRECTED,
        }
        assert memory.get_metadata(a) == meta
        old_b = memory.get_metadata(b)
        full = memory.retrieve(a)
        assert full.experience.intensity == 1
        assert full.metadata.weight == meta.weight
        assert full.metadata.expires_at == meta.expires_at + ceil(2 * meta.weight)
        assert memory.get_metadata(b) == old_b
        with pytest.raises(KeyError):
            memory.retrieve(uuid4())
