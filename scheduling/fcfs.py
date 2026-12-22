"""
FCFS scheduler: the lane whose front vehicle arrived first is served first.

Non-preemptive and starvation-free, but one early arrival in a nearly empty
lane can hold up a long queue elsewhere (the convoy effect).
"""

from scheduling.scheduler import Scheduler, tie_break


class FCFSScheduler(Scheduler):
    name = "FCFS"

    def schedule(self, lane_requests):
        return min(lane_requests, key=lambda r: (r.oldest_arrival, tie_break(r)))
