"""
Performance metrics.

PLACEHOLDER. SimulationManager calls:

    MetricsCalculator().compute(completed_vehicles, sim_time, busy_time) -> dict

``completed_vehicles`` is a list of Vehicle objects with arrival_time,
start_time, waiting_time and completion_time set. Expected keys in the result:
"avg_waiting_time", "avg_turnaround_time", "throughput_per_min",
"utilization_pct". The dashboard shows "pending" while this raises.
"""


class MetricsCalculator:
    def compute(self, completed_vehicles, sim_time, busy_time) -> dict:
        raise NotImplementedError("Performance metrics")
