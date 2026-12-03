"""
FCFS scheduler.

PLACEHOLDER: the simulation detects NotImplementedError and falls back to a
simple rotation, so the app runs until this is implemented.
"""

from scheduling.scheduler import Scheduler


class FCFSScheduler(Scheduler):
    name = "FCFS"

    def schedule(self, lane_requests):
        raise NotImplementedError("FCFS scheduling")
