"""Thread-safe event log used for the dashboard log panel and test evidence."""

import threading
from collections import Counter, deque
from dataclasses import dataclass


@dataclass(frozen=True)
class LogEvent:
    sim_time: float
    category: str
    message: str

    def format(self) -> str:
        return f"[{self.sim_time:7.1f}s] {self.category:<9} {self.message}"


class EventLogger:
    """
    Collects simulation events from many threads.

    Categories: SYSTEM, GEN, SCHED, SIGNAL, MUTEX, SEM, INTERSECT,
    EMERGENCY, BANKER.
    """

    def __init__(self, clock=None, maxlen: int = 400, echo: bool = False):
        self._clock = clock
        self._lock = threading.Lock()
        self._events = deque(maxlen=maxlen)
        self._counts = Counter()
        self.echo = echo

    def log(self, category: str, message: str) -> LogEvent:
        t = self._clock.now() if self._clock is not None else 0.0
        event = LogEvent(t, category, message)
        with self._lock:
            self._events.append(event)
            self._counts[category] += 1
        if self.echo:
            print(event.format(), flush=True)
        return event

    def recent(self, n: int = 20) -> tuple:
        with self._lock:
            if n >= len(self._events):
                return tuple(self._events)
            return tuple(list(self._events)[-n:])

    def all(self) -> tuple:
        with self._lock:
            return tuple(self._events)

    def count(self, category: str) -> int:
        with self._lock:
            return self._counts[category]

    def contains(self, text: str) -> bool:
        with self._lock:
            return any(text in e.message for e in self._events)
