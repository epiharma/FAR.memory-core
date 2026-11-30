import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path

from .domain import integer, number


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryConfig:
    initial_ttl_coefficient: float
    retrieval_ttl_coefficient: float
    propagation_ttl_coefficient: float
    max_transition_gap: float
    gc_interval_seconds: float
    base_weight: float = 1.0
    affective_decay_factor: float = 0.5
    max_propagation_depth: int = 10

    def __post_init__(self) -> None:
        for key, value in asdict(self).items():
            if number(value, key) < 0:
                raise ValueError(f"{key} must be nonnegative")
        for key in ("base_weight", "initial_ttl_coefficient", "gc_interval_seconds"):
            if getattr(self, key) <= 0:
                raise ValueError(f"{key} must be positive")
        if not 0 < self.affective_decay_factor < 1:
            raise ValueError("decay must be strictly between zero and one")
        integer(self.max_propagation_depth, "max_propagation_depth", 0)

    @classmethod
    def from_toml(cls, path: str | Path) -> "MemoryConfig":
        with open(path, "rb") as stream:
            return cls(**tomllib.load(stream)["memory"])
