from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from heapq import heapify, heappop, heappush
from logging import getLogger
from threading import TIMEOUT_MAX, Event, Thread
from uuid import UUID

from .storage import GraphReader


class ExpirationQueue:
    def __init__(self) -> None:
        self._heap: list[tuple[float, UUID]] = []

    def rebuild(self, graph: GraphReader) -> None:
        self._heap = [(graph.get(n).metadata.expires_at, n) for n in graph.nodes()]
        heapify(self._heap)

    def update(self, deadlines: Iterable[tuple[float, UUID]]) -> None:
        for entry in deadlines:
            heappush(self._heap, entry)

    def due(self, now: float, graph: GraphReader) -> set[UUID]:
        due = set()
        while self._heap and self._heap[0][0] <= now:
            deadline, node = heappop(self._heap)
            if (
                node in graph.nodes()
                and graph.get(node).metadata.expires_at == deadline
            ):
                due.add(node)
        return due


class Background:
    def __init__(self, cadence: float, collect: Callable[[], None]) -> None:
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="far-maintenance"
        )
        self._stop = Event()

        def periodic() -> None:
            while not self._stop.wait(min(cadence, TIMEOUT_MAX)):
                try:
                    collect()
                except Exception:
                    getLogger(__name__).exception("garbage collection failed")

        self._gc = Thread(target=periodic, name="far-gc", daemon=True)
        self._gc.start()

    def submit(self, work: Callable[[], None]) -> None:
        def logged() -> None:
            try:
                work()
            except Exception:
                getLogger(__name__).exception("background maintenance failed")

        self._executor.submit(logged)

    def drain(self) -> None:
        self._executor.submit(lambda: None).result()

    def close(self) -> None:
        self._stop.set()
        self._gc.join()
        self._executor.shutdown(wait=True)
