"""Vehicle data model (H-03). Vehicles are plain data objects, NOT threads."""

from typing import Optional

from config import EMERGENCY_TYPES, VEHICLE_PATHS, VEHICLE_TYPES

WAITING = "waiting"
CROSSING = "crossing"
COMPLETED = "completed"


class Vehicle:
    def __init__(self, vehicle_id: int, direction: str, arrival_time: float,
                 vehicle_type: str = "car", priority: Optional[int] = None,
                 turn: str = "straight"):
        if vehicle_type not in VEHICLE_TYPES:
            raise ValueError(f"Unknown vehicle type: {vehicle_type}")
        if turn not in ("left", "straight", "right"):
            raise ValueError(f"Unknown turn: {turn}")
        self.vehicle_id = vehicle_id
        self.turn = turn
        self.direction = direction
        self.arrival_time = arrival_time
        self.vehicle_type = vehicle_type
        self.priority = priority if priority is not None else VEHICLE_TYPES[vehicle_type]["priority"]
        self.waiting_time = 0.0
        self.holds_slot = True    # False for an emergency vehicle that joined a full lane
        self.status = WAITING
        self.start_time: Optional[float] = None       # entered the intersection
        self.completion_time: Optional[float] = None  # cleared the intersection

    @property
    def is_emergency(self) -> bool:
        return self.vehicle_type in EMERGENCY_TYPES

    @property
    def zones(self) -> tuple:
        """Intersection zones this vehicle drives through, in order."""
        return VEHICLE_PATHS[self.direction][self.turn]

    def mark_crossing(self, now: float) -> None:
        self.status = CROSSING
        self.start_time = now
        self.waiting_time = now - self.arrival_time

    def mark_completed(self, now: float) -> None:
        self.status = COMPLETED
        self.completion_time = now

    @property
    def turnaround_time(self) -> Optional[float]:
        if self.completion_time is None:
            return None
        return self.completion_time - self.arrival_time

    def __repr__(self) -> str:
        return (f"Vehicle(#{self.vehicle_id} {self.vehicle_type} from {self.direction}, "
                f"prio={self.priority}, {self.status})")
