"""Tests for mutexes, semaphores and the intersection access protocol (Hadia)."""

import random
import threading
import time
import unittest

from simulation.intersection_manager import IntersectionManager
from synchronization.mutex_manager import Mutex, MutexManager
from synchronization.semaphore_manager import CountingSemaphore
from utils.helpers import SimulationClock
from utils.logger import EventLogger


class MutexTests(unittest.TestCase):
    def test_mutual_exclusion_under_contention(self):
        mutex = Mutex("counter")
        state = {"value": 0}

        def worker():
            for _ in range(2000):
                with mutex.hold("worker", log=False):
                    v = state["value"]
                    time.sleep(0)          # force a context switch inside the section
                    state["value"] = v + 1

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(state["value"], 16000)
        self.assertEqual(mutex.stats()["acquisitions"], 16000)
        self.assertIsNone(mutex.owner)

    def test_owner_is_recorded_and_logged(self):
        logger = EventLogger()
        mutex = MutexManager(logger).get("intersection")
        with mutex.hold("SignalController"):
            self.assertEqual(mutex.owner, "SignalController")
        self.assertTrue(logger.contains("acquired by SignalController"))
        self.assertTrue(logger.contains("released by SignalController"))

    def test_untracked_hold_does_not_change_stats(self):
        mutex = Mutex("m")
        with mutex.hold("gui", track=False):
            self.assertTrue(mutex.locked())
        self.assertEqual(mutex.stats()["acquisitions"], 0)


class SemaphoreTests(unittest.TestCase):
    def test_never_exceeds_capacity(self):
        sem = CountingSemaphore("slots", 3, log_events=False)
        lock = threading.Lock()
        inside = {"now": 0, "max": 0}

        def worker():
            for _ in range(50):
                sem.acquire("w")
                with lock:
                    inside["now"] += 1
                    inside["max"] = max(inside["max"], inside["now"])
                time.sleep(0.0005)
                with lock:
                    inside["now"] -= 1
                sem.release("w")

        threads = [threading.Thread(target=worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertLessEqual(inside["max"], 3)
        self.assertEqual(sem.available, 3)

    def test_non_blocking_acquire_fails_when_empty(self):
        sem = CountingSemaphore("s", 1, log_events=False)
        self.assertTrue(sem.acquire("a", timeout=0))
        self.assertFalse(sem.acquire("b", timeout=0))
        sem.release("a")
        self.assertTrue(sem.acquire("b", timeout=0))

    def test_over_release_is_an_error(self):
        sem = CountingSemaphore("s", 2, log_events=False)
        with self.assertRaises(ValueError):
            sem.release()


class IntersectionTests(unittest.TestCase):
    def _make(self, capacity=1):
        clock = SimulationClock()
        clock.resume()
        logger = EventLogger(clock)
        return IntersectionManager(clock, logger, MutexManager(logger), capacity=capacity)

    def test_tc08_conflicting_access_never_simultaneous(self):
        """Many threads hammer the intersection; conflicting movements never overlap."""
        im = self._make(capacity=1)
        stop = threading.Event()
        lock = threading.Lock()
        inside: list = []
        errors: list = []

        def worker(seed):
            rng = random.Random(seed)
            for _ in range(40):
                d = rng.choice("NSEW")
                if im.request_access(d, f"T{seed}", stop):
                    with lock:
                        if inside:
                            errors.append((d, list(inside)))
                        inside.append(d)
                    time.sleep(0.001)
                    with lock:
                        inside.remove(d)
                    im.release(d, f"T{seed}")

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(im.violations, 0)
        self.assertEqual(im.semaphore.available, 1)

    def test_conflict_guard_is_independent_of_semaphore(self):
        """Even with capacity 2, perpendicular movements are refused; opposite ones allowed."""
        im = self._make(capacity=2)
        stop = threading.Event()
        self.assertTrue(im.request_access("N", "c", stop))
        self.assertFalse(im.request_access("E", "c", stop))     # N and E cross
        self.assertEqual(im.conflicts_prevented, 1)
        self.assertTrue(im.request_access("S", "c", stop))      # N and S do not cross
        im.release("S", "c")
        im.release("N", "c")
        self.assertEqual(im.semaphore.available, 2)

    def test_vehicle_entering_without_access_is_flagged(self):
        from models.vehicle import Vehicle
        im = self._make()
        im.vehicle_enter(Vehicle(1, "E", 0.0), "test")
        self.assertEqual(im.violations, 1)


if __name__ == "__main__":
    unittest.main()
