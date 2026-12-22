"""
Performance metrics, using the usual CPU-scheduling definitions:

    waiting time    = start_time - arrival_time        (time spent in the queue)
    turnaround time = completion_time - arrival_time   (queue + crossing)
    throughput      = completed vehicles per simulated minute
    utilization     = share of time the intersection was allocated

Only completed vehicles are counted, so also look at the number still waiting
when comparing algorithms: a starved lane does not show up in the averages.
"""


def _mean(values) -> float:
    values = list(values)
    return sum(values) / len(values) if values else 0.0


class MetricsCalculator:
    def compute(self, completed_vehicles, sim_time, busy_time) -> dict:
        waits = [v.waiting_time for v in completed_vehicles]
        by_lane: dict = {}
        for v in completed_vehicles:
            by_lane.setdefault(v.direction, []).append(v.waiting_time)
        return {
            "avg_waiting_time": _mean(waits),
            "max_waiting_time": max(waits, default=0.0),
            "avg_turnaround_time": _mean(v.turnaround_time for v in completed_vehicles),
            "avg_emergency_wait": _mean(v.waiting_time for v in completed_vehicles if v.is_emergency),
            "throughput_per_min": len(waits) * 60.0 / sim_time if sim_time > 0 else 0.0,
            "utilization_pct": min(100.0, 100.0 * busy_time / sim_time) if sim_time > 0 else 0.0,
            "avg_wait_by_lane": {d: _mean(w) for d, w in sorted(by_lane.items())},
        }
