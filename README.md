# Smart Traffic Management System (STMS)

Operating Systems Lab project, BS(CS)-5B, Fall 2026.
Hadia Ishtiaq (02-134242-051) and Ayesha Nadeem (02-134242-093).

STMS is a Pygame simulation of a four-way intersection. It uses OS concepts to run the signals: worker threads, CPU-scheduling policies applied to lanes, mutexes, counting semaphores, emergency preemption and Banker's Algorithm.

## Run

```bash
pip install -r requirements.txt
python main.py                          # dashboard
python main.py --headless 120 --speed 10 --seed 3   # no GUI, prints a summary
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

### Placeholder modules

These modules are not implemented yet and raise `NotImplementedError`: the schedulers in `scheduling/`, `synchronization/resource_graph.py`, `analytics/metrics.py` and `analytics/comparison.py`. The integration code catches this and keeps the simulation running:

* **Schedulers.** The controller uses a simple N→E→S→W rotation and logs `<ALGO>*fallback`. The dashboard also shows a "pending" note.
* **Metrics.** The stats card shows "pending".

When each module is implemented, the app uses it automatically. No integration changes are needed. The interfaces are documented in each file's docstring and in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Banker's Algorithm

`synchronization/bankers_algorithm.py` avoids deadlock on the intersection. The box is split into four quadrant zones. Each movement (N, S, E, W) is a process that claims two zones, its entry zone and then its exit zone. A step is granted only if the state after it is safe. Otherwise the movement waits and the controller retries. This prevents four-way gridlock, where every movement holds one zone and waits for the next. Opposite movements use different zones, so N+S or E+W can share a green. The full model is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
