"""Shared helpers: a pausable simulation clock and a thread-safe ID source."""

import threading
import time


class SimulationClock:
    """
    Simulated time source shared by every thread.

    Simulated time advances at ``speed`` x real time while running and is
    frozen while paused, so every worker that measures time through this
    clock pauses automatically (TC-10).
    """

    def __init__(self, speed: float = 1.0):
        self._lock = threading.Lock()
        self._speed = float(speed)
        self._sim_base = 0.0      # simulated seconds accumulated so far
        self._real_base = None    # real time of last resume; None = paused

    # -- state changes ----------------------------------------------------
    def resume(self) -> None:
        with self._lock:
            if self._real_base is None:
                self._real_base = time.monotonic()

    def pause(self) -> None:
        with self._lock:
            if self._real_base is not None:
                self._sim_base += (time.monotonic() - self._real_base) * self._speed
                self._real_base = None

    def set_speed(self, speed: float) -> None:
        with self._lock:
            if self._real_base is not None:
                now = time.monotonic()
                self._sim_base += (now - self._real_base) * self._speed
                self._real_base = now
            self._speed = float(speed)

    # -- queries ----------------------------------------------------------
    @property
    def running(self) -> bool:
        with self._lock:
            return self._real_base is not None

    @property
    def speed(self) -> float:
        with self._lock:
            return self._speed

    def now(self) -> float:
        with self._lock:
            if self._real_base is None:
                return self._sim_base
            return self._sim_base + (time.monotonic() - self._real_base) * self._speed

    # -- waiting ----------------------------------------------------------
    def wait_hint(self, target: float, cap: float = 0.02) -> float:
        """
        Real seconds a polling loop should wait before checking again for
        simulated time ``target``. It is never more than ``cap``, and shorter
        when the target is close, so events stay precise at high speeds.
        """
        with self._lock:
            if self._real_base is None:
                return cap
            now = self._sim_base + (time.monotonic() - self._real_base) * self._speed
            speed = self._speed
        return max(0.001, min(cap, (target - now) / speed))

    def wait_until(self, target: float, stop_event: threading.Event, poll: float = 0.02) -> bool:
        """Block until simulated time reaches ``target``. Returns False if stopped."""
        while self.now() < target:
            if stop_event.wait(self.wait_hint(target, poll)):
                return False
        return True

    def sleep(self, duration: float, stop_event: threading.Event) -> bool:
        return self.wait_until(self.now() + duration, stop_event)


class IdGenerator:
    """Thread-safe monotonically increasing integer IDs (shared by all generators)."""

    def __init__(self, start: int = 1):
        self._lock = threading.Lock()
        self._next = start

    def __call__(self) -> int:
        with self._lock:
            value = self._next
            self._next += 1
            return value


def fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"
