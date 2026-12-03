"""
SJF scheduler.

PLACEHOLDER: the simulation falls back to a simple rotation until implemented.
"""

from scheduling.scheduler import Scheduler


class SJFScheduler(Scheduler):
    name = "SJF"

    def schedule(self, lane_requests):
        raise NotImplementedError("SJF scheduling")
