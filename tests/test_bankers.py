"""Banker's Algorithm tests (TC-09)."""

import threading
import unittest

from config import (CONFLICTS, MOVEMENT_MAX_CLAIMS, MOVEMENT_STEPS, RESOURCE_NAMES,
                    RESOURCE_TOTALS)
from synchronization.bankers_algorithm import BankersAlgorithm


def textbook():
    """Silberschatz example: 5 processes, resources A=10, B=5, C=7."""
    bank = BankersAlgorithm(
        ("A", "B", "C"), (10, 5, 7),
        {"P0": (7, 5, 3), "P1": (3, 2, 2), "P2": (9, 0, 2), "P3": (2, 2, 2), "P4": (4, 3, 3)},
    )
    for pid, alloc in {"P0": (0, 1, 0), "P1": (2, 0, 0), "P2": (3, 0, 2),
                       "P3": (2, 1, 1), "P4": (0, 0, 2)}.items():
        assert bank.request_resources(pid, alloc), pid
    return bank


class BankersTests(unittest.TestCase):
    def test_initial_state_is_safe(self):
        bank = BankersAlgorithm(RESOURCE_NAMES, RESOURCE_TOTALS, MOVEMENT_MAX_CLAIMS)
        safe, sequence = bank.is_safe()
        self.assertTrue(safe)
        self.assertCountEqual(sequence, MOVEMENT_MAX_CLAIMS.keys())
        self.assertEqual(bank.available, RESOURCE_TOTALS)

    def test_textbook_state_is_safe(self):
        bank = textbook()
        self.assertEqual(bank.available, (3, 3, 2))
        self.assertEqual(bank.need("P0"), (7, 4, 3))
        safe, sequence = bank.is_safe()
        self.assertTrue(safe)
        self.assertEqual(len(sequence), 5)
        self.assertSequenceEqual(sequence, ["P1", "P3", "P4", "P0", "P2"])

    def test_textbook_safe_request_is_granted(self):
        bank = textbook()
        self.assertTrue(bank.request_resources("P1", (1, 0, 2)))
        self.assertEqual(bank.available, (2, 3, 0))
        self.assertEqual(bank.allocation("P1"), (3, 0, 2))
        self.assertTrue(bank.is_safe()[0])

    def test_textbook_unsafe_request_is_denied_and_rolled_back(self):
        bank = textbook()
        self.assertTrue(bank.request_resources("P1", (1, 0, 2)))
        before = bank.snapshot()
        # Available (2,3,0) would drop to (2,1,0): nobody could finish.
        self.assertFalse(bank.request_resources("P0", (0, 2, 0)))
        after = bank.snapshot()
        self.assertEqual(before["available"], after["available"])
        self.assertEqual(before["allocation"], after["allocation"])
        self.assertEqual(before["need"], after["need"])

    def test_request_exceeding_available_waits(self):
        bank = textbook()
        self.assertTrue(bank.request_resources("P1", (1, 0, 2)))
        self.assertFalse(bank.request_resources("P4", (3, 3, 0)))   # only (2,3,0) free

    def test_request_exceeding_claim_is_denied(self):
        bank = textbook()
        self.assertFalse(bank.request_resources("P3", (1, 0, 0)))   # P3 needs only (0,1,1)

    def test_release_restores_resources(self):
        bank = BankersAlgorithm(RESOURCE_NAMES, RESOURCE_TOTALS, MOVEMENT_MAX_CLAIMS)
        self.assertTrue(bank.request_resources("N", MOVEMENT_MAX_CLAIMS["N"]))
        self.assertEqual(bank.need("N"), (0, 0, 0, 0))
        bank.release_resources("N")
        self.assertEqual(bank.available, RESOURCE_TOTALS)
        self.assertEqual(bank.need("N"), MOVEMENT_MAX_CLAIMS["N"])

    def test_partial_release(self):
        bank = textbook()
        bank.release_resources("P2", (1, 0, 0))
        self.assertEqual(bank.allocation("P2"), (2, 0, 2))
        self.assertEqual(bank.need("P2"), (7, 0, 0))
        with self.assertRaises(ValueError):
            bank.release_resources("P2", (5, 0, 0))

    def test_zone_model_matches_conflict_matrix(self):
        """Two movements conflict exactly when their paths share a zone."""
        for a, ca in MOVEMENT_MAX_CLAIMS.items():
            for b, cb in MOVEMENT_MAX_CLAIMS.items():
                if a != b:
                    shares = any(x and y for x, y in zip(ca, cb))
                    self.assertEqual(shares, b in CONFLICTS[a], (a, b))

    def test_opposite_movements_hold_zones_together(self):
        bank = BankersAlgorithm(RESOURCE_NAMES, RESOURCE_TOTALS, MOVEMENT_MAX_CLAIMS)
        self.assertTrue(bank.request_resources("N", MOVEMENT_MAX_CLAIMS["N"]))
        self.assertTrue(bank.request_resources("S", MOVEMENT_MAX_CLAIMS["S"]))
        self.assertFalse(bank.request_resources("E", MOVEMENT_STEPS["E"][0]))   # zone busy
        bank.release_resources("N")
        bank.release_resources("S")
        self.assertTrue(bank.request_resources("E", MOVEMENT_MAX_CLAIMS["E"]))

    def test_four_way_gridlock_is_avoided(self):
        """
        Each movement grabs its entry zone. Three of them can do so safely,
        but if the fourth did too, every movement would wait for the next
        one's zone (circular wait = deadlock). Banker's refuses that step.
        """
        bank = BankersAlgorithm(RESOURCE_NAMES, RESOURCE_TOTALS, MOVEMENT_MAX_CLAIMS)
        for d in ("N", "E", "S"):
            self.assertTrue(bank.request_resources(d, MOVEMENT_STEPS[d][0]), d)
            self.assertTrue(bank.is_safe()[0])
        self.assertEqual(bank.available, (0, 1, 0, 0))        # only zone_NW is free
        self.assertFalse(bank.request_resources("W", MOVEMENT_STEPS["W"][0]))
        self.assertEqual(bank.available, (0, 1, 0, 0))        # rolled back
        safe, sequence = bank.is_safe()
        self.assertTrue(safe)
        self.assertEqual(sequence[0], "S")                    # S can finish first via zone_NW

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            BankersAlgorithm(("A",), (1,), {"P": (2,)})        # claim > total
        bank = BankersAlgorithm(RESOURCE_NAMES, RESOURCE_TOTALS, MOVEMENT_MAX_CLAIMS)
        with self.assertRaises(ValueError):
            bank.request_resources("N", (1, 0))                 # wrong length
        with self.assertRaises(KeyError):
            bank.request_resources("X", (0, 0, 0, 0))           # unknown process

    def test_concurrent_requests_never_over_allocate(self):
        bank = BankersAlgorithm(RESOURCE_NAMES, RESOURCE_TOTALS, MOVEMENT_MAX_CLAIMS)
        errors = []

        def worker(pid):
            for _ in range(300):
                if bank.request_resources(pid, MOVEMENT_MAX_CLAIMS[pid]):
                    snap = bank.snapshot()
                    if any(a < 0 for a in snap["available"]) or not snap["safe"]:
                        errors.append(snap)
                    bank.release_resources(pid)

        threads = [threading.Thread(target=worker, args=(d,)) for d in MOVEMENT_MAX_CLAIMS]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(bank.available, RESOURCE_TOTALS)


if __name__ == "__main__":
    unittest.main()
