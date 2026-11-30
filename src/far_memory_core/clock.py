"""Inject one agent-owned timeline into every component using logical seconds."""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from threading import RLock
from time import monotonic
from typing import Protocol

from .domain import number


class Clock(Protocol):
    def now(self) -> float: ...
    def restoring(self, logical_time: float) -> AbstractContextManager[None]:
        """Install time offline, reverting it if the enclosed replacement fails."""
        ...


class AgentClock:
    def __init__(self, source: Callable[[], float] = monotonic) -> None:
        self._source = source
        self._lock = RLock()
        self._elapsed = 0.0
        self._anchor: float | None = None

    def now(self) -> float:
        with self._lock:
            if self._anchor is None:
                return self._elapsed
            return number(self._elapsed + (self._source() - self._anchor), "clock time")

    def resume(self) -> None:
        with self._lock:
            if self._anchor is None:
                self._anchor = number(self._source(), "clock source")

    def pause(self) -> None:
        with self._lock:
            self._elapsed = self.now()
            self._anchor = None

    @contextmanager
    def restoring(self, logical_time: float) -> Iterator[None]:
        number(logical_time, "clock time")
        with self._lock:
            if self._anchor is not None:
                raise RuntimeError("pause the shared clock before restore")
            previous = self._elapsed
            self._elapsed = logical_time
            try:
                yield
            except BaseException:
                self._elapsed = previous
                raise
