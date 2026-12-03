"""
LaneRequest - the shared input format of the integration contract (TRD 5.4).

The SignalController builds one LaneRequest per non-empty lane and passes the
list to ``Scheduler.schedule(lane_requests)``. A scheduler returns either the
chosen LaneRequest or its direction string.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class LaneRequest:
    direction: str
    queue_length: int
    oldest_arrival: float          # FCFS: earliest arrival time in the lane
    estimated_clear_time: float    # SJF: queue_length * average crossing time
    max_priority: int              # Priority: highest vehicle priority in the lane
    has_emergency: bool
    last_served: float             # sim time this lane last received green (aging / RR)
    request_time: float            # sim time the request was built

    @property
    def waiting_time(self) -> float:
        """How long the oldest vehicle in this lane has been waiting."""
        return self.request_time - self.oldest_arrival
