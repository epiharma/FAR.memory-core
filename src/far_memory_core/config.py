import tomllib
from dataclasses import dataclass
from pathlib import Path

from far_contracts import AgentDuration

from .domain import integer, number


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryConfig:
    initial_ttl_coefficient_ns: AgentDuration
    retrieval_ttl_coefficient_ns: AgentDuration
    propagation_ttl_coefficient_ns: AgentDuration
    max_transition_gap_ns: AgentDuration
    gc_interval_seconds: float
    base_weight: float = 1.0
    affective_decay_factor: float = 0.5
    max_propagation_depth: int = 10

    def __post_init__(self) -> None:
        integer(self.initial_ttl_coefficient_ns, "initial_ttl_coefficient_ns", 1)
        for key in (
            "retrieval_ttl_coefficient_ns",
            "propagation_ttl_coefficient_ns",
            "max_transition_gap_ns",
        ):
            integer(getattr(self, key), key, 0)
        for key in ("base_weight", "gc_interval_seconds"):
            if number(getattr(self, key), key) <= 0:
                raise ValueError(f"{key} must be positive")
        if not 0 < number(self.affective_decay_factor, "affective_decay_factor") < 1:
            raise ValueError("decay must be strictly between zero and one")
        integer(self.max_propagation_depth, "max_propagation_depth", 0)

    @classmethod
    def from_toml(cls, path: str | Path) -> "MemoryConfig":
        with open(path, "rb") as stream:
            return cls(**tomllib.load(stream)["memory"])
