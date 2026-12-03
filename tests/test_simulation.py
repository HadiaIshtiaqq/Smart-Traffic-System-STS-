"""Tests for lanes, generators, signal controller and lifecycle (Hadia)."""

import time
import unittest

from config import DIRECTIONS
from models.traffic_lane import TrafficLane
from models.vehicle import Vehicle
from simulation.signal_controller import compute_green_time
from simulation.simulation_manager import SimState, SimulationManager
from utils.helpers import SimulationClock


def wait_for(predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


class GreenTimeTests(unittest.TestCase):
    def test_trd_example(self):
        # 8 vehicles, 2 s each, 2 s startup -> 18 s
        self.assertEqual(compute_green_time(8, tv=2, ts=2, g_min=5, g_max=30), 18)

    def test_clamped(self):
        self.assertEqual(compute_green_time(0, tv=2, ts=2, g_min=5, g_max=30), 5)
        self.assertEqual(compute_green_time(50, tv=2, ts=2, g_min=5, g_max=30), 30)


class LaneTests(unittest.TestCase):
    def test_bounded_buffer(self):
        lane = TrafficLane("N", capacity=3)
        for i in range(3):
            self.assertTrue(lane.reserve_slot("gen", timeout=0))
            lane.enqueue(Vehicle(i, "N", float(i)))
        self.assertFalse(lane.reserve_slot("gen", timeout=0))   # full -> producer must wait
        v = lane.dequeue(5.0)
        self.assertEqual(v.vehicle_id, 0)                        # FIFO
        self.assertTrue(lane.reserve_slot("gen", timeout=0))     # consumer freed a slot

    def test_rejects_wrong_direction(self):
        lane = TrafficLane("N", capacity=3)
        with self.assertRaises(ValueError):
            lane.enqueue(Vehicle(1, "E", 0.0))

    def test_emergency_detection_queries(self):
        lane = TrafficLane("W", capacity=5)
        lane.enqueue(Vehicle(1, "W", 0.0, "car"))
        self.assertFalse(lane.has_emergency())
        lane.enqueue(Vehicle(2, "W", 1.0, "ambulance"))
        self.assertTrue(lane.has_emergency())
        self.assertEqual(lane.max_priority(), 3)


class ClockTests(unittest.TestCase):
    def test_pause_freezes_time(self):
        clock = SimulationClock(speed=10)
        clock.resume()
        time.sleep(0.05)
        clock.pause()
        t = clock.now()
        time.sleep(0.05)
        self.assertEqual(clock.now(), t)
        self.assertGreater(t, 0.2)


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.m = SimulationManager(speed=10, seed=42, arrival_scale=0.5)

    def tearDown(self):
        self.m.stop()

    def test_tc01_tc02_start_and_vehicles_enter_correct_queues(self):
        self.m.start()
        self.assertEqual(self.m.state, SimState.RUNNING)
        self.assertTrue(all(alive for _, alive in self.m.snapshot().threads))
        self.assertTrue(wait_for(lambda: self.m.snapshot().total_generated >= 12))
        for d in DIRECTIONS:
            for v in self.m.lanes[d].snapshot():
                self.assertEqual(v.direction, d)
        self.assertTrue(wait_for(lambda: self.m.snapshot().total_completed >= 3))

    def test_tc10_tc11_pause_and_resume(self):
        self.m.start()
        wait_for(lambda: self.m.snapshot().total_completed >= 2)
        self.m.pause()
        s1 = self.m.snapshot()
        time.sleep(0.3)
        s2 = self.m.snapshot()
        self.assertEqual(s1.sim_time, s2.sim_time)
        self.assertEqual(s1.total_generated, s2.total_generated)
        self.assertEqual(s1.total_completed, s2.total_completed)
        self.m.resume()
        self.assertTrue(wait_for(lambda: self.m.snapshot().sim_time > s2.sim_time + 1))

    def test_tc12_reset_clears_state(self):
        self.m.start()
        wait_for(lambda: self.m.snapshot().total_generated >= 5)
        self.m.reset()
        snap = self.m.snapshot()
        self.assertEqual(snap.state, "STOPPED")
        self.assertEqual(snap.total_generated, 0)
        self.assertEqual(snap.total_completed, 0)
        self.assertEqual(snap.sim_time, 0.0)
        self.m.start()
        self.assertTrue(wait_for(lambda: self.m.snapshot().total_generated >= 1))

    def test_tc13_heavy_traffic_stays_valid(self):
        self.m.adjust_traffic(1.0)                 # far above capacity
        self.m.start()
        # Wait for the condition instead of a fixed sleep, so a slow machine cannot fail it.
        self.assertTrue(wait_for(lambda: sum(self.m.snapshot().blocked_producers.values()) > 0))
        self.assertTrue(wait_for(lambda: self.m.snapshot().total_completed >= 10))
        snap = self.m.snapshot()
        for d in DIRECTIONS:
            normal = [v for v in snap.queues[d] if not v.is_emergency]
            self.assertLessEqual(len(normal), snap.lane_capacity)
        self.assertEqual(snap.intersection["violations"], 0)

    def test_tc14_runtime_algorithm_switch(self):
        self.m.start()
        self.m.set_algorithm("SJF")
        self.assertEqual(self.m.algorithm, "SJF")
        self.assertTrue(wait_for(lambda: self.m.logger.contains("[SJF")))


class RobustnessTests(unittest.TestCase):
    def test_intensity_zero_then_back_resumes_traffic(self):
        m = SimulationManager(speed=20, seed=1, arrival_scale=0.0)
        try:
            m.start()
            time.sleep(0.3)
            self.assertEqual(m.snapshot().total_generated, 0)
            m.adjust_traffic(1.0)
            self.assertTrue(wait_for(lambda: m.snapshot().total_generated >= 5, timeout=5))
        finally:
            m.stop()

    def test_scheduler_error_falls_back_instead_of_crashing(self):
        class Broken:
            name, time_quantum = "BROKEN", None

            def schedule(self, lane_requests):
                raise ValueError("bug in scheduler")

        m = SimulationManager(speed=20, seed=3, arrival_scale=0.5)
        m.schedulers["FCFS"] = Broken()
        try:
            m.start()
            self.assertTrue(wait_for(lambda: m.snapshot().total_completed >= 3))
            self.assertTrue(m.controller.is_alive())
            self.assertTrue(m.logger.contains("raised ValueError"))
        finally:
            m.stop()

    def test_start_after_stop_runs_again(self):
        m = SimulationManager(speed=20, seed=2, arrival_scale=0.5)
        try:
            m.start()
            m.stop()
            m.start()
            self.assertEqual(m.state, SimState.RUNNING)
            self.assertTrue(all(alive for _, alive in m.snapshot().threads))
            self.assertTrue(wait_for(lambda: m.snapshot().total_generated >= 1))
        finally:
            m.stop()

    def test_opposite_approaches_share_green_on_separate_threads(self):
        m = SimulationManager(speed=10, seed=1, arrival_scale=0.0)
        try:
            # Fill both lanes before starting, so the first phase sees both of them.
            for d in ("N", "S"):
                for _ in range(5):
                    self.assertTrue(m.lanes[d].reserve_slot("test", timeout=0))
                    m.lanes[d].enqueue(Vehicle(m._ids(), d, 0.0))
            m.start()
            both = lambda: set(m.snapshot().intersection["occupants"]) == {"N", "S"}
            self.assertTrue(wait_for(both))
            snap = m.snapshot()
            self.assertEqual(snap.signals["N"], "GREEN")
            self.assertEqual(snap.signals["S"], "GREEN")
            self.assertEqual(snap.signals["E"], "RED")
            self.assertTrue(m.logger.contains("acquired by Approach-N"))
            self.assertTrue(m.logger.contains("acquired by Approach-S"))
            self.assertTrue(wait_for(lambda: m.snapshot().total_completed >= 10))
            self.assertEqual(m.snapshot().intersection["violations"], 0)
        finally:
            m.stop()

    def test_ambulance_is_not_stuck_behind_blocked_producer(self):
        import random
        import threading
        from simulation.vehicle_generator import VehicleGenerator
        from utils.helpers import IdGenerator
        from utils.logger import EventLogger

        clock = SimulationClock(speed=10)
        clock.resume()
        stop = threading.Event()
        lane = TrafficLane("W", capacity=2)
        gen = VehicleGenerator(lane, clock, EventLogger(clock), IdGenerator(), lambda d: 0.0,
                               stop, random.Random(1))
        gen.start()
        try:
            for _ in range(3):                       # third car blocks: lane is full
                gen.inject("car")
            self.assertTrue(wait_for(lambda: gen.blocked == 1))
            gen.inject("ambulance")
            self.assertTrue(wait_for(lane.has_emergency, timeout=2))
            self.assertEqual(lane.normal_count(), 2)     # still within capacity
            self.assertEqual(len(lane), 3)               # ambulance is the overflow
            # Dequeuing the ambulance must not release a slot it never took.
            while (v := lane.dequeue()) is not None and not v.is_emergency:
                pass
            self.assertLessEqual(lane.slots.available, lane.capacity)
        finally:
            stop.set()
            gen.join(1)


class TimingTests(unittest.TestCase):
    def test_crossing_times_are_exact(self):
        from config import CROSS_TIME
        m = SimulationManager(speed=20, seed=5, arrival_scale=0.5)
        try:
            m.start()
            self.assertTrue(wait_for(lambda: len(m.completed_vehicles()) >= 8))
            for v in m.completed_vehicles():
                self.assertAlmostEqual(v.completion_time - v.start_time, CROSS_TIME, places=6)
        finally:
            m.stop()


class EmergencyTests(unittest.TestCase):
    def test_tc07_safe_preemption(self):
        m = SimulationManager(speed=10, seed=1, arrival_scale=0.0)   # no random traffic
        try:
            m.start()
            for _ in range(7):
                m.spawn_vehicle("E", "car")
            self.assertTrue(wait_for(lambda: m.snapshot().signals["E"] == "GREEN"))
            m.spawn_vehicle("N", "ambulance")
            ambulance_done = lambda: any(v.vehicle_type == "ambulance" for v in m.completed_vehicles())
            self.assertTrue(wait_for(ambulance_done))
            # East still had cars left when the ambulance was served -> green was preempted.
            self.assertGreater(len(m.lanes["E"]), 0)
            self.assertGreaterEqual(m.snapshot().preemptions, 1)
            self.assertTrue(m.logger.contains("safe preemption"))
            # Yellow and all-red happened before the emergency green.
            msgs = [e.message for e in m.logger.all()]
            i_pre = next(i for i, s in enumerate(msgs) if "safe preemption" in s)
            later = msgs[i_pre:]
            self.assertLess(later.index("E YELLOW (2.0s)"), next(i for i, s in enumerate(later)
                                                                 if s.startswith("N GREEN")))
            self.assertEqual(m.snapshot().intersection["violations"], 0)
            # Normal scheduling resumes for the remaining East cars.
            self.assertTrue(wait_for(lambda: len(m.lanes["E"]) == 0))
        finally:
            m.stop()


if __name__ == "__main__":
    unittest.main()
