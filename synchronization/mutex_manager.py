"""
Mutex locks (H-07).

A ``Mutex`` wraps ``threading.Lock`` and records who holds it, how often it
was acquired, and how often a thread had to wait for it (contention). Events
are written to the log so mutual exclusion is visible in the dashboard.
"""

import threading
from contextlib import contextmanager
from typing import Optional


class Mutex:
    def __init__(self, name: str, logger=None):
        self.name = name
        self._lock = threading.Lock()
        self._meta = threading.Lock()   # protects the statistics below
        self._logger = logger
        self._owner: Optional[str] = None
        self.acquisitions = 0
        self.contentions = 0

    def acquire(self, owner: str, log: bool = True, timeout: float = -1) -> bool:
        if not self._lock.acquire(blocking=False):
            with self._meta:
                self.contentions += 1
            if not self._lock.acquire(timeout=timeout):
                return False
        with self._meta:
            self._owner = owner
            self.acquisitions += 1
        if log and self._logger:
            self._logger.log("MUTEX", f"Mutex '{self.name}' acquired by {owner}")
        return True

    def release(self, log: bool = True) -> None:
        with self._meta:
            owner = self._owner
            self._owner = None
        self._lock.release()
        if log and self._logger:
            self._logger.log("MUTEX", f"Mutex '{self.name}' released by {owner}")

    @contextmanager
    def hold(self, owner: str, log: bool = True, track: bool = True):
        """
        Context manager for a critical section. ``track=False`` is used for
        short read-only sections (e.g. GUI snapshots) so they still get mutual
        exclusion but are not counted in the owner/acquisition statistics.
        """
        if not track:
            with self._lock:
                yield self
            return
        self.acquire(owner, log=log)
        try:
            yield self
        finally:
            self.release(log=log)

    @property
    def owner(self) -> Optional[str]:
        with self._meta:
            return self._owner

    def locked(self) -> bool:
        return self._lock.locked()

    def stats(self) -> dict:
        with self._meta:
            return {"name": self.name, "owner": self._owner,
                    "acquisitions": self.acquisitions, "contentions": self.contentions}


class MutexManager:
    """Owns the named mutexes used across the simulation."""

    def __init__(self, logger=None):
        self._logger = logger
        self._registry_lock = threading.Lock()
        self._mutexes: dict[str, Mutex] = {}

    def get(self, name: str) -> Mutex:
        with self._registry_lock:
            if name not in self._mutexes:
                self._mutexes[name] = Mutex(name, self._logger)
            return self._mutexes[name]

    def stats(self) -> list:
        with self._registry_lock:
            mutexes = list(self._mutexes.values())
        return [m.stats() for m in mutexes]
