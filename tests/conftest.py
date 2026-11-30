from dataclasses import dataclass

import pytest

from far_memory_core.clock import AgentClock
from far_memory_core.config import MemoryConfig


@dataclass
class Tick:
    time: float = 0

    def __call__(self):
        return self.time


@pytest.fixture
def tick():
    return Tick()


@pytest.fixture
def clock(tick):
    clock = AgentClock(tick)
    clock.resume()
    return clock


@pytest.fixture
def config():
    # Explicit test coefficients in logical seconds.
    return MemoryConfig(
        initial_ttl_coefficient=10,
        retrieval_ttl_coefficient=2,
        propagation_ttl_coefficient=4,
        max_transition_gap=1,
        gc_interval_seconds=1000,
    )
