"""
Smart Traffic Management System (STMS) - entry point.

    python main.py                      # Pygame dashboard
    python main.py --headless 60        # run 60 sim-seconds without GUI, print summary
    python main.py --compare             # compare all algorithms, save chart and CSV
    python main.py --deadlock-demo       # four-way gridlock with and without Banker's
    python main.py --speed 2 --seed 7 --algorithm RR
"""

import argparse
import json
import time

from config import ALGORITHMS, ARRIVAL_SCALE, DEFAULT_ALGORITHM, DEFAULT_SPEED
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


def run_comparison(args) -> None:
    from analytics.comparison import compare_algorithms, format_table, save_chart, save_csv
    seeds = range(args.seed or 1, (args.seed or 1) + args.runs)
    print(f"Comparing {', '.join(ALGORITHMS)}: {args.runs} runs of {args.compare:g} simulated seconds each")
    results = compare_algorithms(duration=args.compare, seeds=seeds, arrival_scale=args.traffic,
                                 progress=lambda done, total: print(f"  {done}/{total} runs finished", flush=True))
    print("\n" + format_table(results))
    save_csv(results, "results/comparison.csv")
    save_chart(results, "results/comparison.png")
    print("\nSaved results/comparison.csv and results/comparison.png")


def main() -> None:
    parser = argparse.ArgumentParser(description="Smart Traffic Management System")
    parser.add_argument("--headless", type=float, metavar="SECONDS",
                        help="run without GUI for SECONDS of simulated time")
    parser.add_argument("--speed", type=float, default=DEFAULT_SPEED, help="simulation speed multiplier")
    parser.add_argument("--seed", type=int, default=None, help="random seed for reproducible arrivals")
    parser.add_argument("--algorithm", choices=ALGORITHMS, default=DEFAULT_ALGORITHM)
    parser.add_argument("--traffic", type=float, default=ARRIVAL_SCALE, help="traffic intensity (default %(default)s)")
    parser.add_argument("--compare", type=float, nargs="?", const=180.0, metavar="SECONDS",
                        help="compare all algorithms over SECONDS of simulated time (default 180)")
    parser.add_argument("--runs", type=int, default=3, help="runs per algorithm for --compare")
    parser.add_argument("--deadlock-demo", action="store_true", help="show how Banker's avoids gridlock")
    parser.add_argument("--verbose", action="store_true", help="print every event to the console")
    args = parser.parse_args()

    if args.deadlock_demo:
        from synchronization.deadlock_demo import print_demo
        print_demo()
        return
    if args.compare is not None:
        if args.compare <= 0 or args.runs < 1:
            parser.error("--compare and --runs must be positive")
        run_comparison(args)
        return

    manager = SimulationManager(speed=args.speed, seed=args.seed, algorithm=args.algorithm,
                                arrival_scale=args.traffic,
                                echo_logs=args.verbose)
    if args.headless:
        run_headless(manager, args.headless)
    else:
        from gui.dashboard import TrafficDashboard
        TrafficDashboard(manager).run()


if __name__ == "__main__":
    main()
