"""
Priority scheduler: emergency lanes first, then the densest lane.

    effective priority = queue_length + AGING_RATE * waiting_time

The queue length is the base priority (dense lanes matter more). Aging raises
the priority of a lane the longer its front vehicle waits, so a quiet lane is
never starved. A lane holding an emergency vehicle always beats one that does
not. (The controller also preempts a running green for emergencies.)
"""

from config import AGING_RATE
from scheduling.scheduler import Scheduler, tie_break


class PriorityScheduler(Scheduler):
    name = "PRIORITY"

    def __init__(self, aging_rate: float = AGING_RATE):
        self.aging_rate = aging_rate

    def effective_priority(self, request) -> float:
        return request.queue_length + self.aging_rate * request.waiting_time

    def schedule(self, lane_requests):
        return min(lane_requests,
                   key=lambda r: (not r.has_emergency, -r.max_priority if r.has_emergency else 0,
                                  -self.effective_priority(r), r.oldest_arrival, tie_break(r)))
