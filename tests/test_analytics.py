"""Tests for metrics and the comparison engine."""

import os
import tempfile
import unittest

from analytics.comparison import COLUMNS, compare_algorithms, format_table, save_chart, save_csv
from analytics.metrics import MetricsCalculator
from models.vehicle import Vehicle


def done(vid, direction, arrival, start, end, kind="car"):
    v = Vehicle(vid, direction, arrival, kind)
    v.mark_crossing(start)
    v.mark_completed(end)
    return v


class MetricsTests(unittest.TestCase):
    def test_hand_computed_values(self):
        m = MetricsCalculator().compute(
            [done(1, "N", 0, 4, 6), done(2, "N", 2, 10, 12), done(3, "E", 5, 8, 10, "ambulance")], 30, 12)
        self.assertAlmostEqual(m["avg_waiting_time"], (4 + 8 + 3) / 3)
        self.assertAlmostEqual(m["avg_turnaround_time"], (6 + 10 + 5) / 3)
        self.assertEqual(m["max_waiting_time"], 8)
        self.assertEqual(m["avg_emergency_wait"], 3)
        self.assertEqual(m["throughput_per_min"], 6)
        self.assertEqual(m["utilization_pct"], 40)
        self.assertEqual(m["avg_wait_by_lane"], {"E": 3, "N": 6})

    def test_no_vehicles_and_no_time(self):
        m = MetricsCalculator().compute([], 0, 0)
        self.assertEqual(m["avg_waiting_time"], 0)
        self.assertEqual(m["throughput_per_min"], 0)


class ComparisonTests(unittest.TestCase):
    def test_runs_and_exports(self):
        steps = []
        results = compare_algorithms(("FCFS", "RR"), duration=30, seeds=(1,), arrival_scale=0.5,
                                     progress=lambda d, t: steps.append((d, t)))
        self.assertEqual(steps, [(1, 2), (2, 2)])
        self.assertEqual(list(results), ["FCFS", "RR"])
        for r in results.values():
            self.assertGreater(r["completed"], 0)
            self.assertEqual(r["violations"], 0)
            self.assertTrue(all(key in r for key, *_ in COLUMNS))
        self.assertIn("Avg waiting time", format_table(results))
        with tempfile.TemporaryDirectory() as tmp:
            csv_path, png_path = os.path.join(tmp, "out", "c.csv"), os.path.join(tmp, "c.png")
            save_csv(results, csv_path)
            save_chart(results, png_path)
            with open(csv_path, encoding="utf-8") as f:
                self.assertEqual(len(f.read().splitlines()), 3)
            self.assertGreater(os.path.getsize(png_path), 5000)


if __name__ == "__main__":
    unittest.main()
