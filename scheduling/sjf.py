"""
SJF scheduler: the lane with the shortest estimated clearing time goes first.

The "burst time" of a lane is queue_length * Tv. Pure SJF can starve a busy
lane for ever, so a lane whose front vehicle has waited longer than
``starvation_limit`` is served first (oldest first among such lanes).
"""

from config import STARVATION_LIMIT
from scheduling.scheduler import Scheduler, tie_break


class SJFScheduler(Scheduler):
    name = "SJF"

    def __init__(self, starvation_limit: float = STARVATION_LIMIT):
        self.starvation_limit = starvation_limit

    def schedule(self, lane_requests):
        starving = [r for r in lane_requests if r.waiting_time > self.starvation_limit]
        if starving:
            return min(starving, key=lambda r: (r.oldest_arrival, tie_break(r)))
        return min(lane_requests,
                   key=lambda r: (r.estimated_clear_time, r.oldest_arrival, tie_break(r)))
