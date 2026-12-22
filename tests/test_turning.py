"""Tests for turning movements, Banker's claims and the Resource Allocation Graph."""

import time
import unittest

from config import (DIRECTIONS, MOVEMENT_MAX_CLAIMS, MOVEMENT_STEPS, RESOURCE_NAMES, RESOURCE_TOTALS,
                    TURN_MAX_CLAIMS, TURN_REQUESTS)
from models.vehicle import Vehicle
from simulation.simulation_manager import SimulationManager
from synchronization.bankers_algorithm import BankersAlgorithm
from synchronization.deadlock_demo import gridlock_with_bankers, gridlock_without_avoidance
from synchronization.resource_graph import ResourceAllocationGraph
from tests.test_simulation import wait_for


def make_bank():
    return BankersAlgorithm(RESOURCE_NAMES, RESOURCE_TOTALS, MOVEMENT_MAX_CLAIMS)


class ClaimTests(unittest.TestCase):
    def test_opposite_right_turns_cannot_both_be_claimed(self):
        bank = make_bank()
        for d in ("N", "S"):
            self.assertTrue(bank.request_resources(d, MOVEMENT_MAX_CLAIMS[d]))
        self.assertTrue(bank.declare_claim("N", TURN_MAX_CLAIMS["N"]))     # S can still finish first
        self.assertFalse(bank.request_resources("N", TURN_REQUESTS["N"]))  # but S holds the zone now
        self.assertFalse(bank.declare_claim("S", TURN_MAX_CLAIMS["S"]))    # circular wait
        self.assertEqual(bank.snapshot()["max"]["S"], MOVEMENT_MAX_CLAIMS["S"])
        self.assertTrue(bank.is_safe()[0])
        bank.release_resources("S")
        self.assertTrue(bank.request_resources("N", TURN_REQUESTS["N"]))

    def test_claim_cannot_drop_below_allocation(self):
        bank = make_bank()
        bank.request_resources("N", MOVEMENT_MAX_CLAIMS["N"])
        with self.assertRaises(ValueError):
            bank.declare_claim("N", MOVEMENT_STEPS["N"][0])


class GraphTests(unittest.TestCase):
    def test_four_way_gridlock_is_a_cycle(self):
        graph = gridlock_without_avoidance()
        cycle = graph.find_cycle()
        self.assertEqual(cycle[0], cycle[-1])
        self.assertEqual(set(cycle), {*DIRECTIONS, *RESOURCE_NAMES})
        self.assertTrue(graph.has_deadlock())

    def test_bankers_avoids_it_and_everyone_finishes(self):
        graph, log, finished = gridlock_with_bankers()
        self.assertFalse(graph.has_deadlock())
        self.assertTrue(finished)
        self.assertTrue(any("DENIED" in line for line in log))

    def test_waiting_without_cycle_is_not_deadlock(self):
        graph = ResourceAllocationGraph(("A", "B")).build({"P": (1, 0), "Q": (0, 1)}, {"P": (0, 1)})
        self.assertEqual(set(graph.edges), {("A", "P"), ("B", "Q"), ("P", "B")})
        self.assertEqual(graph.find_cycle(), [])

    def test_wrong_vector_length(self):
        with self.assertRaises(ValueError):
            ResourceAllocationGraph(("A",)).build({"P": (1, 0)}, {})


class TurningSimulationTests(unittest.TestCase):
    def _run(self, lanes, count):
        """Fill the lanes, run until ``count`` vehicles completed, return the manager."""
        m = SimulationManager(speed=20, seed=1, arrival_scale=0.0)
        self.addCleanup(m.stop)
        for d, turns in lanes.items():
            for turn in turns:
                self.assertTrue(m.lanes[d].reserve_slot("test", timeout=0))
                m.lanes[d].enqueue(Vehicle(m._ids(), d, 0.0, turn=turn))
        m.start()
        self.assertTrue(wait_for(lambda: len(m.completed_vehicles()) == count),
                        f"stuck: {m.summary()}")
        self.assertEqual(m.snapshot().intersection["violations"], 0)
        return m

    def test_right_turn_waits_for_oncoming_traffic(self):
        m = self._run({"N": ["straight", "right"], "S": ["straight"] * 6}, 8)
        done = m.completed_vehicles()
        turn = next(v for v in done if v.turn == "right")
        before = [v for v in done if v.direction == "S" and v.completion_time <= turn.start_time]
        after = [v for v in done if v.direction == "S" and v.start_time >= turn.completion_time]
        self.assertGreaterEqual(len(before), 3)                 # it really waited
        self.assertEqual(len(before) + len(after), 6)           # and never overlapped
        self.assertEqual(m.snapshot().intersection["turns_delayed"], 1)

    def test_opposite_right_turns_do_not_deadlock(self):
        m = self._run({"N": ["straight", "right", "right"], "S": ["straight", "right", "right"],
                       "E": ["right"] * 3, "W": ["right"] * 3}, 12)
        self.assertGreater(m.snapshot().intersection["bankers"]["denied"], 0)
        self.assertTrue(wait_for(lambda: not m.snapshot().intersection["occupants"]))
        self.assertEqual(m.snapshot().intersection["bankers"]["available"], RESOURCE_TOTALS)

    def test_left_turns_flow_with_oncoming_traffic(self):
        m = self._run({"E": ["left"] * 3, "W": ["straight"] * 3}, 6)
        self.assertEqual(m.snapshot().intersection["turns_delayed"], 0)

    def test_every_algorithm_is_safe_under_heavy_traffic(self):
        managers = [SimulationManager(speed=10, seed=8, algorithm=a, arrival_scale=0.8)
                    for a in ("FCFS", "SJF", "RR", "PRIORITY")]
        for m in managers:
            self.addCleanup(m.stop)
            m.start()
        time.sleep(1)
        for m in managers:
            m.spawn_vehicle("W", "ambulance")
        for m in managers:
            self.assertTrue(wait_for(lambda: m.clock.now() > 100, timeout=20))
            snap = m.snapshot()
            self.assertEqual(snap.intersection["violations"], 0)
            self.assertGreater(snap.total_completed, 30)
            self.assertFalse(m.logger.contains("fallback"))
            self.assertFalse(m.logger.contains("error"))


if __name__ == "__main__":
    unittest.main()
