"""
Priority scheduler.

PLACEHOLDER: the simulation falls back to a simple rotation until implemented.
"""

from scheduling.scheduler import Scheduler


class PriorityScheduler(Scheduler):
    name = "PRIORITY"

    def schedule(self, lane_requests):
        raise NotImplementedError("Priority scheduling")
