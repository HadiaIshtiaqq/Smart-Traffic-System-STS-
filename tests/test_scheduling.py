"""Scheduling policy tests (TC-03 to TC-06)."""

import unittest

from models.lane_request import LaneRequest
from scheduling.fcfs import FCFSScheduler
from scheduling.priority import PriorityScheduler
from scheduling.round_robin import RoundRobinScheduler
from scheduling.sjf import SJFScheduler


def req(direction, queue=1, arrival=0.0, now=20.0, emergency=False, last_served=0.0):
    return LaneRequest(direction, queue, arrival, queue * 1.0, 3 if emergency else 1,
                       emergency, last_served, now)


def pick(scheduler, *requests):
    return scheduler.schedule(list(requests)).direction


class FCFSTests(unittest.TestCase):
    def test_tc03_earliest_arrival_first(self):
        self.assertEqual(pick(FCFSScheduler(), req("N", 9, 12), req("S", 1, 8), req("E", 5, 10)), "S")

    def test_tie_goes_to_least_recently_served(self):
        self.assertEqual(pick(FCFSScheduler(), req("N", last_served=9), req("W", last_served=2)), "W")


class SJFTests(unittest.TestCase):
    def test_tc04_shortest_queue_first(self):
        self.assertEqual(pick(SJFScheduler(), req("N", 6, 1), req("E", 2, 9), req("W", 4, 3)), "E")

    def test_equal_queues_use_arrival_order(self):
        self.assertEqual(pick(SJFScheduler(), req("N", 3, 5), req("W", 3, 2)), "W")

    def test_starving_lane_is_served(self):
        sjf = SJFScheduler(starvation_limit=30)
        self.assertEqual(pick(sjf, req("N", 9, 0, now=30), req("E", 1, 29, now=30)), "E")
        self.assertEqual(pick(sjf, req("N", 9, 0, now=31), req("E", 1, 29, now=31)), "N")


class RoundRobinTests(unittest.TestCase):
    def test_tc05_circular_order(self):
        rr = RoundRobinScheduler()
        lanes = [req(d) for d in "NSEW"]
        self.assertEqual([pick(rr, *lanes) for _ in range(6)], ["N", "E", "S", "W", "N", "E"])

    def test_empty_lanes_are_skipped(self):
        rr = RoundRobinScheduler()
        self.assertEqual([pick(rr, req("W"), req("E")) for _ in range(3)], ["E", "W", "E"])

    def test_quantum(self):
        self.assertEqual(RoundRobinScheduler(5).time_quantum, 5)
        with self.assertRaises(ValueError):
            RoundRobinScheduler(0)


class PriorityTests(unittest.TestCase):
    def test_tc06_densest_lane_first(self):
        self.assertEqual(pick(PriorityScheduler(), req("N", 3), req("E", 8), req("W", 5)), "E")

    def test_emergency_beats_density(self):
        self.assertEqual(pick(PriorityScheduler(), req("N", 9), req("W", 1, 19, emergency=True)), "W")

    def test_aging_prevents_starvation(self):
        p = PriorityScheduler(aging_rate=0.1)
        self.assertEqual(pick(p, req("N", 8, 100, now=100), req("W", 1, 40, now=100)), "N")
        self.assertEqual(pick(p, req("N", 8, 120, now=120), req("W", 1, 40, now=120)), "W")


if __name__ == "__main__":
    unittest.main()
