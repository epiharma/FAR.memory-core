import pytest
from far_clock import AgentClock, ManualTimeSource

from far_memory_core.config import MemoryConfig


class Tick(ManualTimeSource):
    @property
    def time(self):
        return self.now_ns()

    @time.setter
    def time(self, value):
        self.advance(value - self.now_ns())


@pytest.fixture
def tick():
    return Tick()


@pytest.fixture
def clock(tick):
    owner = AgentClock(tick)
    owner.start()
    return owner


@pytest.fixture
def config():
    # Small integer-ns fixtures deliberately exercise quantization.
    return MemoryConfig(
        initial_ttl_coefficient_ns=10,
        retrieval_ttl_coefficient_ns=2,
        propagation_ttl_coefficient_ns=4,
        max_transition_gap_ns=1,
        gc_interval_seconds=1000,
    )
