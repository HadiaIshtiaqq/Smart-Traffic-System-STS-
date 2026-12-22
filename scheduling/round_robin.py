"""
Round Robin scheduler: lanes take turns in a fixed circular order.

``time_quantum`` is the green time of every turn; the controller uses it in
place of the dynamic formula. A lane that is not empty after its quantum
waits for its next turn. Empty lanes are skipped (they are not in the ready
list), and a lane that empties early gives up the rest of its quantum.
"""

from config import RR_ORDER, RR_QUANTUM
from scheduling.scheduler import Scheduler


class RoundRobinScheduler(Scheduler):
    name = "RR"

    def __init__(self, time_quantum: float = RR_QUANTUM, order=RR_ORDER):
        if time_quantum <= 0:
            raise ValueError("time quantum must be positive")
        self.time_quantum = time_quantum
        self._order = tuple(order)
        self._next = 0          # position in the circle where the search starts

    def schedule(self, lane_requests):
        ready = {r.direction: r for r in lane_requests}
        n = len(self._order)
        for step in range(n):
            i = (self._next + step) % n
            if self._order[i] in ready:
                self._next = (i + 1) % n
                return ready[self._order[i]]
        raise ValueError("no ready lane")
