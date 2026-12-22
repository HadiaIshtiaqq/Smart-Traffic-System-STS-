"""
Algorithm comparison engine.

Runs the real multi-threaded simulation without a GUI, once per algorithm and
seed. Every algorithm gets the same seeds, so it faces the same random traffic
(thread timing still differs a little from run to run, so results are averages
over several seeds and not exactly repeatable). Each run is a separate
process, so runs do not slow each other down through Python's GIL.
"""

import csv
import multiprocessing
import os
import time

from config import ALGORITHMS, ARRIVAL_SCALE

COMPARE_SPEED = 10.0
COLUMNS = (                         # key, heading, unit, is a higher value better?
    ("avg_waiting_time", "Avg waiting time", "s", False),
    ("avg_turnaround_time", "Avg turnaround time", "s", False),
    ("max_waiting_time", "Longest wait", "s", False),
    ("throughput_per_min", "Throughput", "vehicles/min", True),
    ("utilization_pct", "Utilization", "%", True),
    ("still_waiting", "Still waiting at end", "vehicles", False),
)


def run_once(job) -> dict:
    """One headless run (executed in a worker process)."""
    from simulation.simulation_manager import SimulationManager
    algorithm, seed, duration, arrival_scale, speed = job
    m = SimulationManager(speed=speed, seed=seed, algorithm=algorithm, arrival_scale=arrival_scale)
    m.start()
    try:
        while m.clock.now() < duration:
            time.sleep(0.02)
        m.pause()                   # freeze, so all numbers describe the same moment
        s = m.summary()
        metrics = m.compute_metrics()
    finally:
        m.stop()
    return {"algorithm": algorithm, "seed": seed, "generated": s["generated"],
            "completed": s["completed"], "still_waiting": s["waiting"],
            "violations": s["safety_violations"],
            **{k: metrics[k] for k in ("avg_waiting_time", "max_waiting_time", "avg_turnaround_time",
                                       "throughput_per_min", "utilization_pct")}}


def compare_algorithms(algorithms=ALGORITHMS, duration=180.0, seeds=(1, 2, 3),
                       arrival_scale=ARRIVAL_SCALE, speed=COMPARE_SPEED,
                       progress=None, cancel=None) -> dict:
    """
    Returns {algorithm: {metric: mean over the seeds}} or {} when cancelled.
    ``progress(done, total)`` is called as runs finish; ``cancel`` is a
    threading.Event that aborts the comparison.
    """
    jobs = [(a, s, duration, arrival_scale, speed) for s in seeds for a in algorithms]
    rows = []
    # Workers mostly sleep (simulated time), so four at once is fine on any PC.
    with multiprocessing.get_context("spawn").Pool(min(4, len(jobs))) as pool:
        results = pool.imap_unordered(run_once, jobs)
        while len(rows) < len(jobs):
            if cancel is not None and cancel.is_set():
                return {}           # leaving the block terminates the workers
            try:
                rows.append(results.next(timeout=0.2))
            except multiprocessing.TimeoutError:
                continue
            if progress:
                progress(len(rows), len(jobs))
    out = {}
    for a in algorithms:
        mine = [r for r in rows if r["algorithm"] == a]
        out[a] = {k: sum(r[k] for r in mine) / len(mine)
                  for k in mine[0] if k not in ("algorithm", "seed", "violations")}
        out[a]["violations"] = sum(r["violations"] for r in mine)
    return out


def format_table(results: dict) -> str:
    lines = [f"{'Metric':<34}" + "".join(f"{a:>10}" for a in results)]
    for key, title, unit, _ in COLUMNS:
        lines.append(f"{title + ' (' + unit + ')':<34}"
                     + "".join(f"{r[key]:>10.1f}" for r in results.values()))
    lines.append(f"{'Safety violations':<34}" + "".join(f"{r['violations']:>10}" for r in results.values()))
    return "\n".join(lines)


def save_csv(results: dict, path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    keys = list(next(iter(results.values())))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["algorithm", *keys])
        w.writerows([a, *(round(r[k], 3) for k in keys)] for a, r in results.items())


def save_chart(results: dict, path: str, dark: bool = False) -> None:
    """Small multiples: one bar chart per metric, each with its own scale."""
    # Figure + Agg directly (no pyplot): safe to call from a background thread.
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    if dark:
        surface, ink, dim, grid, bar = "#1E2D43", "#F8FAFC", "#94A3B8", "#2C3E5A", "#338ced"
    else:
        surface, ink, dim, grid, bar = "#FFFFFF", "#1F2937", "#6B7280", "#E5E7EB", "#257de0"
    fig = Figure(figsize=(11, 5.6), dpi=100, facecolor=surface)
    FigureCanvasAgg(fig)
    names = list(results)
    for i, (key, title, unit, higher) in enumerate(COLUMNS):
        ax = fig.add_subplot(2, 3, i + 1, facecolor=surface)
        values = [results[n][key] for n in names]
        bars = ax.bar(names, values, width=0.5, color=bar, zorder=2)
        ax.bar_label(bars, fmt="%.1f", color=ink, fontsize=9, padding=2)
        ax.set_title(f"{title} ({unit})", color=ink, fontsize=11, loc="left", pad=20)
        ax.text(0, 1.04, "higher is better" if higher else "lower is better",
                transform=ax.transAxes, color=dim, fontsize=8.5)
        ax.set_ylim(0, max(max(values) * 1.15, 1))
        ax.yaxis.grid(True, color=grid, linewidth=0.8, zorder=0)
        ax.tick_params(colors=dim, labelsize=9, length=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(grid)
    fig.tight_layout(h_pad=2.0, w_pad=2.0)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fig.savefig(path, facecolor=surface)
