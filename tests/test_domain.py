from dataclasses import FrozenInstanceError, replace
from uuid import uuid4

import pytest

from far_memory_core.clock import AgentClock
from far_memory_core.config import MemoryConfig
from far_memory_core.domain import Action, Bliss, Pain, PayloadSchema, SensorySnapshot


def test_primitives_and_immutability():
    schema = PayloadSchema("pcm", 1)
    for cls in (Action, SensorySnapshot):
        node = cls(0, 1, schema, b"sample", uuid4())
        with pytest.raises(FrozenInstanceError):
            node.payload = b"changed"
        with pytest.raises(ValueError):
            replace(node, payload=bytearray(b"mutable"))
    for cls in (Pain, Bliss):
        assert cls(1, 1, 0).intensity == 0
        assert cls(0, 1, 1).intensity == 1
        for invalid in (-1, 2, float("nan"), True):
            with pytest.raises(ValueError):
                cls(0, 1, invalid)
        with pytest.raises(ValueError):
            cls(2, 1, 1)
    with pytest.raises(ValueError):
        PayloadSchema("pcm", 0)


def test_config_from_file(tmp_path):
    p = tmp_path / "memory.toml"
    p.write_text(
        "[memory]\ninitial_ttl_coefficient=10\nretrieval_ttl_coefficient=2\n"
        "propagation_ttl_coefficient=3\nmax_transition_gap=4\ngc_interval_seconds=1"
    )
    cfg = MemoryConfig.from_toml(p)
    assert (cfg.base_weight, cfg.affective_decay_factor, cfg.max_propagation_depth) == (
        1,
        0.5,
        10,
    )
    for key, value in [
        ("initial_ttl_coefficient", 0),
        ("retrieval_ttl_coefficient", -1),
        ("affective_decay_factor", 1),
        ("max_propagation_depth", 1.5),
        ("max_transition_gap", float("inf")),
        ("gc_interval_seconds", 0),
    ]:
        with pytest.raises(ValueError):
            replace(cfg, **{key: value})


def test_shared_timeline():
    tick = [500]
    clock = AgentClock(lambda: tick[0])
    clock.resume()
    tick[0] += 5
    clock.pause()
    tick[0] += 1000
    assert clock.now() == 5
    with clock.restoring(2):
        assert clock.now() == 2
    with pytest.raises(ValueError), clock.restoring(99):
        raise ValueError
    clock.resume()
    tick[0] += 7
    assert clock.now() == 9
