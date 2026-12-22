# Smart Traffic Management System (STMS)

Operating Systems Lab project, BS(CS)-5B, Fall 2026.
Hadia Ishtiaq (02-134242-051) and Ayesha Nadeem (02-134242-093).

STMS is a Pygame simulation of a four-way intersection. It uses OS concepts to run the signals: worker threads, CPU-scheduling policies applied to lanes, mutexes, counting semaphores, emergency preemption and Banker's Algorithm.

## Run

Needs Python 3.10 or newer.

```bash
pip install -r requirements.txt
python main.py                          # dashboard
python main.py --headless 120 --speed 10 --seed 3   # no GUI, prints a summary
python main.py --compare                # compare all algorithms -> results/
python main.py --deadlock-demo          # gridlock with and without Banker's
python -m unittest discover -s tests -t .           # tests
```

## Controls

| Action | Mouse | Keyboard |
|---|---|---|
| Start / pause / resume | Start / Pause button | `Space` |
| Reset | Reset | `R` |
| Switch algorithm | Algorithm buttons | `1` FCFS, `2` SJF, `3` RR, `4` Priority |
| Ambulance on an approach | N / S / E / W buttons | `N` `S` `E` `W` |
| Fire truck on an approach | | `Shift` + `N` `S` `E` `W` |
| Simulation speed | 0.5x to 4x buttons | `[` and `]` |
| Traffic intensity | `-` and `+` | `Up` and `Down` |
| Compare algorithms | Compare | `C` |
| Banker's tables and RAG | Banker's / RAG | `G` |
| Quit | Close the window | `Esc` |

## Who owns what

| Area | Owner | Status |
|---|---|---|
| Architecture, folder structure (H-01, H-02) | Hadia | Done |
| `models/` Vehicle, TrafficLane, TrafficSignal, LaneRequest (H-03, H-04) | Hadia | Done |
| `simulation/vehicle_generator.py`, four lane threads (H-05, H-06) | Hadia | Done |
| `synchronization/mutex_manager.py`, `semaphore_manager.py` (H-07, H-08) | Hadia | Done |
| `simulation/intersection_manager.py`, `signal_controller.py` (H-09, H-10) | Hadia | Done |
| `gui/` dashboard, intersection view, control panel (H-11 to H-13) | Hadia | Done |
| `simulation/simulation_manager.py`, scheduler integration (H-14) | Hadia | Done |
| `emergency/emergency_manager.py` (monitor thread plus signal safety) | Hadia, shared | Done |
| `tests/test_synchronization.py`, `tests/test_simulation.py` | Hadia | Done |
| `synchronization/bankers_algorithm.py`, `tests/test_bankers.py` | Hadia | Done |
| `scheduling/` FCFS, SJF, Round Robin, Priority, `tests/test_scheduling.py` | Ayesha (lead per proposal) | Done |
| `synchronization/resource_graph.py`, `deadlock_demo.py` | Ayesha (lead per proposal) | Done |
| `analytics/` metrics and comparison engine, `tests/test_analytics.py` | Ayesha (lead per proposal) | Done |
| Turning vehicles, `gui/overlays.py`, `tests/test_turning.py` | Shared | Done |

## How it works

**Scheduling.** Each lane is a process and the green light is the CPU. The controller asks the selected scheduler which lane goes next; the opposite lane shares the green when it has traffic.

| Algorithm | Rule | Green time |
|---|---|---|
| FCFS | Lane whose front vehicle arrived first | dynamic: `min(16, max(4, N * 1 + 2))` s |
| SJF | Shortest queue; a lane that waited over 45 s goes first | dynamic |
| Round Robin | Fixed circle N, E, S, W; empty lanes skipped | fixed quantum, 6 s |
| Priority | Emergency lanes, then queue length + 0.15 x waiting time (aging) | dynamic |

**Deadlock avoidance.** The box is split into four quadrant zones. A left turn uses one zone, straight two, a right turn three (it cuts across the oncoming lane). Two opposite right turns need each other's zones, which would be a deadlock. Banker's Algorithm grants a zone only if the state stays safe, so one side is delayed. Press `G` to see the tables and the Resource Allocation Graph.

**Comparison.** `C` in the dashboard or `--compare` runs all four algorithms on the same random seeds and charts waiting time, turnaround, throughput and utilization.

![Dashboard](docs/images/dashboard.png)
![Deadlock panel](docs/images/deadlock.png)

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Report: [docs/STMS_Project_Report.docx](docs/STMS_Project_Report.docx).
