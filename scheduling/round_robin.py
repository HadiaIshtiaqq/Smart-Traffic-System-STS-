"""
Round Robin scheduler.

PLACEHOLDER: the simulation falls back to a simple rotation until implemented.
The controller already honours ``time_quantum`` as the fixed green time.
"""

from config import RR_QUANTUM
from scheduling.scheduler import Scheduler


class RoundRobinScheduler(Scheduler):
    name = "RR"

    def __init__(self, time_quantum: float = RR_QUANTUM):
        self.time_quantum = time_quantum

    def schedule(self, lane_requests):
        raise NotImplementedError("Round Robin scheduling")
