"""
IntersectionManager (H-09): coordinates access to the central conflict zone.

Each approach worker thread calls ``request_access`` for its own movement,
so in a paired phase (N+S or E+W) two threads compete here at the same time.
Granting a movement access goes through three independent checks:

1. Banker's Algorithm resource gate - the movement claims its entry zone,
   then its exit zone. Each step is granted only if the state stays safe.
2. Counting semaphore - is a movement slot free? (capacity 2)
3. Mutex-protected occupancy state + conflict matrix - is any conflicting
   movement currently inside? This is a separate safety guard, so even a
   misconfigured semaphore capacity cannot let conflicting traffic in.
"""

import threading
from typing import Optional

from config import CONFLICTS, INTERSECTION_CAPACITY, MOVEMENT_STEPS
from synchronization.semaphore_manager import CountingSemaphore


class IntersectionManager:
    def __init__(self, clock, logger, mutexes, capacity: int = INTERSECTION_CAPACITY,
                 conflicts=CONFLICTS, resource_gate=None):
        self._clock = clock
        self._logger = logger
        self.mutex = mutexes.get("intersection")
        self.semaphore = CountingSemaphore("intersection", capacity, logger)
        self._conflicts = conflicts
        self.resource_gate = resource_gate
        # --- state protected by self.mutex ---
        self._occupants: dict[str, str] = {}   # direction -> owner
        self._in_box: list = []                # vehicles physically inside
        self.conflicts_prevented = 0           # requests refused by the conflict guard
        self.violations = 0                    # must always stay 0 (TC-08)
        self._busy_since: Optional[float] = None
        self._busy_total = 0.0

    # ------------------------------------------------------------------
    # Access protocol
    # ------------------------------------------------------------------
    def request_access(self, direction: str, owner: str, stop_event: threading.Event) -> bool:
        if not self._gate_request(direction):
            return False

        # Counting semaphore: wait for a free movement slot (stop-aware).
        while not self.semaphore.acquire(owner, timeout=0.1):
            if stop_event.is_set():
                self._gate_release(direction)
                return False

        # Mutex-protected critical section: conflict check + occupy.
        with self.mutex.hold(owner):
            conflicting = [d for d in self._occupants if d in self._conflicts[direction]]
            if conflicting or direction in self._occupants:
                self.conflicts_prevented += 1
                granted = False
            else:
                self._occupants[direction] = owner
                if self._busy_since is None:
                    self._busy_since = self._clock.now()
                granted = True

        if not granted:
            self._logger.log("INTERSECT", f"Conflict guard refused {direction} "
                                          f"(occupied by {conflicting or direction})")
            self.semaphore.release(owner)
            self._gate_release(direction)
            return False

        self._logger.log("INTERSECT", f"Intersection Occupied by {direction} movement")
        return True

    def release(self, direction: str, owner: str) -> None:
        with self.mutex.hold(owner):
            if direction not in self._occupants:
                raise RuntimeError(f"{direction} released the intersection without holding it")
            del self._occupants[direction]
            if not self._occupants and self._busy_since is not None:
                self._busy_total += self._clock.now() - self._busy_since
                self._busy_since = None
        self.semaphore.release(owner)
        self._gate_release(direction)
        self._logger.log("INTERSECT", f"Intersection Released by {direction} movement")

    # ------------------------------------------------------------------
    # Vehicles physically entering / leaving the conflict zone
    # ------------------------------------------------------------------
    def vehicle_enter(self, vehicle, owner: str) -> None:
        with self.mutex.hold(owner, log=False):
            unsafe = (
                # entered without its movement holding the zone
                vehicle.direction not in self._occupants
                # or a conflicting movement holds the zone
                or any(d in self._conflicts[vehicle.direction] for d in self._occupants)
                # or a conflicting vehicle is still physically inside
                or any(v.direction in self._conflicts[vehicle.direction] for v in self._in_box)
            )
            if unsafe:
                self.violations += 1
            self._in_box.append(vehicle)
        if unsafe:
            self._logger.log("INTERSECT", f"SAFETY VIOLATION: {vehicle} entered unsafely")

    def vehicle_exit(self, vehicle, owner: str) -> None:
        with self.mutex.hold(owner, log=False):
            if vehicle in self._in_box:
                self._in_box.remove(vehicle)

    def is_clear(self, direction: Optional[str] = None) -> bool:
        """True if the box is empty (or holds no vehicle from ``direction``)."""
        with self.mutex.hold("query", log=False, track=False):
            if direction is None:
                return not self._in_box
            return not any(v.direction == direction for v in self._in_box)

    # ------------------------------------------------------------------
    # Banker's Algorithm gate
    # ------------------------------------------------------------------
    def _gate_request(self, direction: str) -> bool:
        gate = self.resource_gate
        if gate is None:
            return True
        entry, exit_ = MOVEMENT_STEPS[direction]
        try:
            if not gate.request_resources(direction, entry):
                self._logger.log("BANKER", f"Banker's Algorithm delayed {direction}: "
                                           f"entry zone busy or unsafe")
                return False
            if not gate.request_resources(direction, exit_):
                gate.release_resources(direction)
                self._logger.log("BANKER", f"Banker's Algorithm delayed {direction}: "
                                           f"exit zone busy or unsafe")
                return False
        except NotImplementedError:
            self._logger.log("BANKER", "Banker's Algorithm unavailable - "
                                       "resource-safety check skipped")
            self.resource_gate = None
            return True
        self._logger.log("BANKER", f"Banker's Algorithm granted {direction} its zones: safe state")
        return True

    def _gate_release(self, direction: str) -> None:
        gate = self.resource_gate
        if gate is None:
            return
        try:
            gate.release_resources(direction)
        except NotImplementedError:
            self.resource_gate = None

    # ------------------------------------------------------------------
    def busy_time(self) -> float:
        with self.mutex.hold("query", log=False, track=False):
            total = self._busy_total
            if self._busy_since is not None:
                total += self._clock.now() - self._busy_since
            return total

    def snapshot(self) -> dict:
        with self.mutex.hold("snapshot", log=False, track=False):
            occupants = tuple(self._occupants)
            in_box = len(self._in_box)
            prevented = self.conflicts_prevented
            violations = self.violations
        return {
            "occupants": occupants,
            "in_box": in_box,
            "semaphore_available": self.semaphore.available,
            "semaphore_capacity": self.semaphore.capacity,
            "conflicts_prevented": prevented,
            "violations": violations,
        }
