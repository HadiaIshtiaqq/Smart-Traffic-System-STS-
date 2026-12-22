"""
TrafficLane (H-04): one direction's waiting queue.

The deque is protected by a mutex-style lock. Free space is tracked by a
counting semaphore (``slots``), which makes each lane a classic bounded
buffer:

    producer (VehicleGenerator):  slots.acquire()  -> enqueue()
    consumer (approach worker):   dequeue()        -> slots.release()

Emergency vehicles are the one exception: when the lane is full they may
join without a slot (``holds_slot=False``), the way real traffic pulls aside
for an ambulance. Dequeuing them does not release a slot.
"""

import queue
import threading
from collections import deque
from typing import Optional

from models.vehicle import Vehicle
from synchronization.semaphore_manager import CountingSemaphore


class TrafficLane:
    def __init__(self, direction: str, capacity: int,
                 emergency_channel: Optional[queue.Queue] = None):
        self.direction = direction
        self.capacity = capacity
        self._queue: deque[Vehicle] = deque()
        self._lock = threading.Lock()
        self.slots = CountingSemaphore(f"lane-{direction}", capacity, log_events=False)
        self._emergency_channel = emergency_channel
        self.total_arrived = 0
        self.total_departed = 0
        self.last_served = 0.0

    # -- producer side ----------------------------------------------------
    def reserve_slot(self, owner: str, timeout=None) -> bool:
        return self.slots.acquire(owner, timeout=timeout)

    def enqueue(self, vehicle: Vehicle, holds_slot: bool = True) -> None:
        """
        Add a vehicle. Normally the caller must already hold a reserved slot.
        ``holds_slot=False`` is only allowed for emergency vehicles joining a
        full lane.
        """
        if vehicle.direction != self.direction:
            raise ValueError(f"{vehicle} does not belong to lane {self.direction}")
        if not holds_slot and not vehicle.is_emergency:
            raise ValueError("only emergency vehicles may join a lane without a slot")
        vehicle.holds_slot = holds_slot
        with self._lock:
            self._queue.append(vehicle)
            self.total_arrived += 1
        # Notify the emergency monitor outside the lock (FR-10).
        if vehicle.is_emergency and self._emergency_channel is not None:
            self._emergency_channel.put(vehicle)

    # -- consumer side ----------------------------------------------------
    def dequeue(self, now: Optional[float] = None) -> Optional[Vehicle]:
        with self._lock:
            if not self._queue:
                return None
            vehicle = self._queue.popleft()
            self.total_departed += 1
            if now is not None:
                self.last_served = now
        if vehicle.holds_slot:
            self.slots.release()
        return vehicle

    # -- queries ----------------------------------------------------------
    def normal_count(self) -> int:
        """Vehicles occupying a slot (emergency overflow excluded)."""
        with self._lock:
            return sum(1 for v in self._queue if v.holds_slot)

    def __len__(self) -> int:
        with self._lock:
            return len(self._queue)

    def peek(self) -> Optional[Vehicle]:
        with self._lock:
            return self._queue[0] if self._queue else None

    def oldest_arrival(self) -> Optional[float]:
        with self._lock:
            return self._queue[0].arrival_time if self._queue else None

    def has_emergency(self) -> bool:
        with self._lock:
            return any(v.is_emergency for v in self._queue)

    def has_right_turn(self) -> bool:
        with self._lock:
            return any(v.turn == "right" for v in self._queue)

    def earliest_emergency_arrival(self) -> Optional[float]:
        with self._lock:
            times = [v.arrival_time for v in self._queue if v.is_emergency]
        return min(times) if times else None

    def max_priority(self) -> int:
        with self._lock:
            return max((v.priority for v in self._queue), default=0)

    def snapshot(self) -> tuple:
        """Copy of the queue contents (front first) for read-only consumers."""
        with self._lock:
            return tuple(self._queue)
