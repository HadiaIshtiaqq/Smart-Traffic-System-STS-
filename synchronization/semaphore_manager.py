"""
Counting semaphores (H-08).

``CountingSemaphore`` wraps ``threading.Semaphore`` and tracks how many
permits are currently available so the dashboard can display it. It is used
for two resources:

* the central intersection conflict zone (capacity = INTERSECTION_CAPACITY)
* each lane's free slots (capacity = LANE_CAPACITY) - a bounded buffer
  between the lane's generator thread (producer) and the signal controller
  (consumer).
"""

import threading


class CountingSemaphore:
    def __init__(self, name: str, capacity: int, logger=None, log_events: bool = True):
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self.name = name
        self.capacity = capacity
        self._sem = threading.Semaphore(capacity)
        self._count_lock = threading.Lock()
        self._available = capacity
        self._logger = logger
        self._log_events = log_events

    def acquire(self, owner: str = "", timeout=None) -> bool:
        """
        P() / wait(). ``timeout=None`` blocks, ``timeout=0`` never blocks.
        Returns True if a permit was obtained.
        """
        if timeout == 0:
            got = self._sem.acquire(blocking=False)
        else:
            got = self._sem.acquire(timeout=timeout)
        if not got:
            return False
        with self._count_lock:
            self._available -= 1
            remaining = self._available
        if self._log_events and self._logger:
            self._logger.log("SEM", f"Semaphore '{self.name}' acquired by {owner} "
                                    f"({remaining}/{self.capacity} free)")
        return True

    def release(self, owner: str = "") -> None:
        """V() / signal(). Releasing more permits than the capacity is an error."""
        with self._count_lock:
            if self._available >= self.capacity:
                raise ValueError(f"Semaphore '{self.name}' released more times than acquired")
            self._available += 1
            remaining = self._available
            self._sem.release()
        if self._log_events and self._logger:
            self._logger.log("SEM", f"Semaphore '{self.name}' released by {owner} "
                                    f"({remaining}/{self.capacity} free)")

    @property
    def available(self) -> int:
        with self._count_lock:
            return self._available
