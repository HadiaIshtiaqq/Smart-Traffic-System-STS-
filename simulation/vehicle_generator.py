"""
VehicleGenerator (H-05 / H-06): one producer thread per direction.

Arrivals follow a Poisson process: inter-arrival gaps are drawn from an
exponential distribution with the lane's current arrival rate. Vehicles are
data objects; this thread only creates them and places them in the lane.

When the arrival rate changes, the next arrival is drawn again at the new
rate. This is valid because the exponential distribution is memoryless, and
it makes intensity changes (including back up from 0) take effect at once.
"""

import queue
import random
import threading

from config import EMERGENCY_PROBABILITY, EMERGENCY_TYPES, TURN_WEIGHTS, VEHICLE_TYPES
from models.traffic_lane import TrafficLane
from models.vehicle import Vehicle

_NORMAL_TYPES = [t for t, spec in VEHICLE_TYPES.items() if spec["weight"] > 0]
_NORMAL_WEIGHTS = [VEHICLE_TYPES[t]["weight"] for t in _NORMAL_TYPES]


class VehicleGenerator(threading.Thread):
    def __init__(self, lane: TrafficLane, clock, logger, id_source, rate_provider,
                 stop_event: threading.Event, rng: random.Random):
        super().__init__(name=f"Generator-{lane.direction}", daemon=True)
        self.lane = lane
        self.direction = lane.direction
        self._clock = clock
        self._logger = logger
        self._next_id = id_source
        self._rate_provider = rate_provider
        self._stop_event = stop_event
        self._rng = rng
        self._injections: queue.Queue = queue.Queue()   # user-requested normal vehicles
        self._urgent: queue.Queue = queue.Queue()       # user-requested emergency vehicles
        self.generated = 0
        self.blocked = 0          # times the producer found the lane full

    # Called from the GUI thread; the actual creation happens in this thread.
    def inject(self, vehicle_type: str) -> None:
        (self._urgent if vehicle_type in EMERGENCY_TYPES else self._injections).put(vehicle_type)

    def run(self) -> None:
        rate = self._rate()
        next_arrival = self._clock.now() + self._interarrival(rate)
        while not self._stop_event.is_set():
            if not self._clock.running:          # paused
                self._stop_event.wait(0.05)
                continue
            self._drain_urgent()
            try:
                vehicle_type = self._injections.get_nowait()
                self._produce(vehicle_type)
                continue
            except queue.Empty:
                pass
            now = self._clock.now()
            new_rate = self._rate()
            if new_rate != rate:
                rate = new_rate
                next_arrival = now + self._interarrival(rate)
            if now >= next_arrival:
                self._produce(self._random_type(), arrival_time=next_arrival)
                next_arrival = max(next_arrival, self._clock.now()) + self._interarrival(rate)
            else:
                self._stop_event.wait(self._clock.wait_hint(next_arrival))

    # ------------------------------------------------------------------
    def _rate(self) -> float:
        return self._rate_provider(self.direction)

    def _interarrival(self, rate: float) -> float:
        return self._rng.expovariate(rate) if rate > 0 else float("inf")

    def _random_type(self) -> str:
        if self._rng.random() < EMERGENCY_PROBABILITY:
            return self._rng.choice(EMERGENCY_TYPES)
        return self._rng.choices(_NORMAL_TYPES, weights=_NORMAL_WEIGHTS, k=1)[0]

    def _drain_urgent(self) -> None:
        while True:
            try:
                vehicle_type = self._urgent.get_nowait()
            except queue.Empty:
                return
            self._produce(vehicle_type)

    def _produce(self, vehicle_type: str, arrival_time=None) -> None:
        if arrival_time is None:
            arrival_time = self._clock.now()
        vehicle = Vehicle(self._next_id(), self.direction, arrival_time, vehicle_type,
                          turn=self._rng.choices(list(TURN_WEIGHTS), list(TURN_WEIGHTS.values()))[0])
        holds_slot = self.lane.reserve_slot(self.name, timeout=0)
        if not holds_slot and vehicle.is_emergency:
            # Emergency vehicles never wait for a slot: they join the full lane.
            self._logger.log("SEM", f"Lane {self.direction} full - {vehicle_type.replace('_', ' ')} "
                                    f"#{vehicle.vehicle_id} joins without a slot")
        elif not holds_slot:
            # Bounded buffer: wait for a free slot in the lane (semaphore P()).
            self.blocked += 1
            self._logger.log("SEM", f"Lane {self.direction} full ({self.lane.capacity}) - "
                                    f"{self.name} blocked on lane semaphore")
            while not self.lane.reserve_slot(self.name, timeout=0.1):
                if self._stop_event.is_set():
                    return
                self._drain_urgent()             # an ambulance is never stuck behind us
            holds_slot = True
        self.lane.enqueue(vehicle, holds_slot=holds_slot)
        self.generated += 1
        if vehicle.is_emergency:
            self._logger.log("GEN", f"{vehicle_type.replace('_', ' ').title()} #{vehicle.vehicle_id} "
                                    f"entered {self.direction} queue")
