"""
Smart Traffic Management System (STMS) - entry point.

    python main.py                      # Pygame dashboard
    python main.py --headless 60        # run 60 sim-seconds without GUI, print summary
    python main.py --speed 2 --seed 7 --algorithm RR
"""

import argparse
import json
import time

from config import ALGORITHMS, DEFAULT_ALGORITHM, DEFAULT_SPEED
from simulation.simulation_manager import SimulationManager


def run_headless(manager: SimulationManager, duration: float) -> None:
    manager.start()
    last_report = 0.0
    try:
        while manager.clock.now() < duration:
            time.sleep(0.1)
            if manager.clock.now() - last_report >= 10:
                last_report = manager.clock.now()
                s = manager.summary()
                print(f"t={s['sim_time']:>6}s  generated={s['generated']}  completed={s['completed']}  "
                      f"queues={s['queues']}  preemptions={s['preemptions']}  "
                      f"violations={s['safety_violations']}", flush=True)
    finally:
        manager.stop()
    print("\nFinal summary:")
    print(json.dumps(manager.summary(), indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Smart Traffic Management System")
    parser.add_argument("--headless", type=float, metavar="SECONDS",
                        help="run without GUI for SECONDS of simulated time")
    parser.add_argument("--speed", type=float, default=DEFAULT_SPEED, help="simulation speed multiplier")
    parser.add_argument("--seed", type=int, default=None, help="random seed for reproducible arrivals")
    parser.add_argument("--algorithm", choices=ALGORITHMS, default=DEFAULT_ALGORITHM)
    parser.add_argument("--verbose", action="store_true", help="print every event to the console")
    args = parser.parse_args()

    manager = SimulationManager(speed=args.speed, seed=args.seed, algorithm=args.algorithm,
                                echo_logs=args.verbose)
    if args.headless:
        run_headless(manager, args.headless)
    else:
        from gui.dashboard import TrafficDashboard
        TrafficDashboard(manager).run()


if __name__ == "__main__":
    main()
